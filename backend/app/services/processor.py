from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import (
    ExtractionResult,
    HumanReviewHistory,
    Invoice,
    InvoiceLineItem,
    ValidationResult,
)
from app.services.ai_extractor import extract_structured_invoice
from app.services.duplicate_service import (
    detect_and_store_duplicates,
    normalize_invoice_number,
    normalize_vendor_name,
)
from app.services.ocr_service import extract_document_text
from app.services.validation_service import validate_invoice_record

logger = logging.getLogger(__name__)


def compute_review_requirements(
    invoice: Invoice,
    latest_extraction: ExtractionResult | None,
    validation_summary: dict,
    duplicate_matches: list,
) -> tuple[bool, list[str]]:
    """
    Determine whether an invoice must be flagged for human review and explain why.
    Final approval is always a human clerk responsibility.
    """
    reasons: list[str] = []

    if invoice.processing_status == "failed":
        reasons.append("Document processing failed.")
    if latest_extraction and not latest_extraction.schema_valid:
        reasons.append("AI or fallback extraction response failed structured schema validation.")
    if latest_extraction and latest_extraction.ocr_used:
        if latest_extraction.text_extraction_method == "unavailable":
            reasons.append("OCR could not run because no OCR engine was available.")
        if latest_extraction.ocr_warnings:
            reasons.append("OCR text quality or scan clarity warning requires verification.")
            if not (latest_extraction.raw_text or "").strip():
                for warning in latest_extraction.ocr_warnings:
                    if warning != "Very little readable text could be extracted from the document.":
                        reasons.append(f"OCR failure detail: {warning}")
        if latest_extraction.ocr_quality_score is not None and latest_extraction.ocr_quality_score < 70.0:
            reasons.append(f"Low OCR confidence ({latest_extraction.ocr_quality_score:.1f}%).")

    if latest_extraction and latest_extraction.extraction_method == "fallback_rule_based":
        reasons.append("Extracted using rule-based fallback instead of AI; verify extracted fields.")

    if validation_summary.get("error_count", 0) > 0:
        reasons.append(
            f"Validation detected {validation_summary['error_count']} error(s) (missing required fields or mismatched totals)."
        )
    elif validation_summary.get("warning_count", 0) > 0:
        reasons.append(f"Validation raised {validation_summary['warning_count']} warning(s).")

    if duplicate_matches:
        exact_count = sum(1 for m in duplicate_matches if m.match_type == "exact_duplicate")
        if exact_count > 0:
            reasons.append(f"Exact duplicate detected ({exact_count} matching invoice).")
        else:
            reasons.append(f"Possible duplicate detected ({len(duplicate_matches)} candidate match).")

    # Even clean invoices require human sign-off before payment; never auto-approve for payment
    if not reasons:
        reasons.append("Awaiting mandatory human accounts review before payment approval.")

    return True, reasons


def run_validation_and_duplicates(db: Session, invoice: Invoice, settings: Settings) -> tuple[ValidationResult, list]:
    """Re-run validation checks and duplicate detection on the current invoice state."""
    latest_extraction = (
        db.query(ExtractionResult)
        .filter(ExtractionResult.invoice_id == invoice.id)
        .order_by(ExtractionResult.created_at.desc())
        .first()
    )

    val_data = validate_invoice_record(
        invoice=invoice,
        latest_extraction=latest_extraction,
        tolerance=settings.validation_rounding_tolerance,
    )
    val_row = ValidationResult(
        invoice_id=invoice.id,
        overall_status=val_data["overall_status"],
        tolerance_used=val_data["tolerance_used"],
        checks=val_data["checks"],
        error_count=val_data["error_count"],
        warning_count=val_data["warning_count"],
    )
    db.add(val_row)
    invoice.validation_status = val_data["overall_status"]

    duplicates = detect_and_store_duplicates(
        db=db,
        invoice=invoice,
        tolerance=settings.validation_rounding_tolerance,
    )

    needs_review, reasons = compute_review_requirements(
        invoice=invoice,
        latest_extraction=latest_extraction,
        validation_summary=val_data,
        duplicate_matches=duplicates,
    )
    invoice.needs_human_review = needs_review
    invoice.review_reasons = reasons
    db.flush()
    return val_row, duplicates


def process_invoice_pipeline(db: Session, invoice: Invoice, settings: Settings) -> Invoice:
    """
    Execute full invoice processing pipeline:
    1. Read PDF text via PyMuPDF or OCR scanned PDFs/images
    2. Extract structured JSON via configured LLM provider (or clearly labelled fallback)
    3. Validate against Pydantic schema and persist ExtractionResult + Invoice fields + LineItems
    4. Run financial validation rules
    5. Run duplicate detection
    6. Set review flags (never auto-approving for payment)
    """
    invoice.processing_status = "processing"
    invoice.error_message = None
    db.flush()

    try:
        text_outcome = extract_document_text(
            storage_path=invoice.storage_path,
            mime_type=invoice.mime_type,
            settings=settings,
        )
        if text_outcome.ocr_used and not text_outcome.raw_text.strip():
            logger.warning(
                "Invoice #%s (%s) OCR yielded no readable text (method=%s): %s",
                invoice.id,
                invoice.original_filename,
                text_outcome.text_extraction_method,
                "; ".join(text_outcome.ocr_warnings) or "no details",
            )
        else:
            logger.info(
                "Invoice #%s (%s) text extracted via %s (%d chars).",
                invoice.id,
                invoice.original_filename,
                text_outcome.text_extraction_method,
                len(text_outcome.raw_text or ""),
            )

        extraction_outcome = extract_structured_invoice(
            raw_text=text_outcome.raw_text,
            settings=settings,
        )

        ext_row = ExtractionResult(
            invoice_id=invoice.id,
            document_type=text_outcome.document_type,
            text_extraction_method=text_outcome.text_extraction_method,
            ocr_used=text_outcome.ocr_used,
            ocr_quality_score=text_outcome.ocr_quality_score,
            ocr_warnings=text_outcome.ocr_warnings,
            raw_text=text_outcome.raw_text,
            extraction_method=extraction_outcome.extraction_method,
            ai_provider=extraction_outcome.ai_provider,
            ai_model=extraction_outcome.ai_model,
            raw_extracted_json=extraction_outcome.raw_extracted_json,
            field_confidences=extraction_outcome.field_confidences,
            schema_valid=extraction_outcome.schema_valid,
            extraction_notes=extraction_outcome.extraction_notes,
        )
        db.add(ext_row)
        db.flush()

        data = extraction_outcome.extracted
        invoice.vendor_name = data.vendor_name
        invoice.normalized_vendor_name = normalize_vendor_name(data.vendor_name)
        invoice.vendor_address = data.vendor_address
        invoice.vendor_tax_id = data.vendor_tax_id
        invoice.invoice_number = data.invoice_number
        invoice.normalized_invoice_number = normalize_invoice_number(data.invoice_number)
        invoice.invoice_date = data.invoice_date
        invoice.due_date = data.due_date
        invoice.currency = data.currency.upper() if data.currency else None
        invoice.po_number = data.po_number
        invoice.subtotal = data.subtotal
        invoice.total_tax = data.total_tax
        invoice.grand_total = data.grand_total
        invoice.is_human_corrected = False

        # Replace line items with freshly extracted ones
        db.query(InvoiceLineItem).filter(InvoiceLineItem.invoice_id == invoice.id).delete(synchronize_session=False)
        for idx, item in enumerate(data.line_items):
            db.add(
                InvoiceLineItem(
                    invoice_id=invoice.id,
                    line_index=idx,
                    description=item.description,
                    quantity=item.quantity,
                    unit_price=item.unit_price,
                    tax_rate=item.tax_rate,
                    line_total=item.line_total,
                    source="extracted",
                )
            )

        invoice.processing_status = "extracted" if extraction_outcome.schema_valid else "failed"
        if not extraction_outcome.schema_valid:
            error_parts = list(extraction_outcome.extraction_notes)
            if text_outcome.ocr_used and not text_outcome.raw_text.strip() and text_outcome.ocr_warnings:
                error_parts.extend(text_outcome.ocr_warnings)
            invoice.error_message = "; ".join(dict.fromkeys(p for p in error_parts if p)) or "Extraction failed validation."

        db.flush()
        db.refresh(invoice)

        _, duplicates = run_validation_and_duplicates(db, invoice, settings)

        # Preserve pending_review or flag automatically if duplicate/error found
        previous_review = invoice.review_status
        if invoice.validation_status == "error" or duplicates or invoice.processing_status == "failed":
            invoice.review_status = "flagged" if (duplicates or invoice.processing_status == "failed") else "pending_review"
        else:
            invoice.review_status = "pending_review"

        db.add(
            HumanReviewHistory(
                invoice_id=invoice.id,
                action="system_processed",
                reviewer_name="Automated Pipeline",
                previous_status=previous_review,
                new_status=invoice.review_status,
                notes=(
                    f"Processed via {text_outcome.text_extraction_method} + {extraction_outcome.extraction_method}. "
                    + " ".join(invoice.review_reasons)
                ),
                changes=[],
            )
        )

        db.commit()
        db.refresh(invoice)
        return invoice

    except Exception as exc:
        invoice.processing_status = "failed"
        invoice.review_status = "flagged"
        invoice.needs_human_review = True
        invoice.error_message = f"Processing error: {type(exc).__name__}: {str(exc)}"
        invoice.review_reasons = [invoice.error_message]
        db.add(
            HumanReviewHistory(
                invoice_id=invoice.id,
                action="system_failed",
                reviewer_name="Automated Pipeline",
                previous_status="pending_review",
                new_status="flagged",
                notes=invoice.error_message,
                changes=[],
            )
        )
        db.commit()
        db.refresh(invoice)
        return invoice
