from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.config import Settings, get_settings
from app.database import get_db
from app.models import (
    DuplicateMatch,
    ExtractionResult,
    HumanReviewHistory,
    Invoice,
    InvoiceLineItem,
    ValidationResult,
)
from app.schemas import (
    DuplicateMatchOut,
    ExtractionResultOut,
    InvoiceDetailOut,
    InvoiceFieldsUpdate,
    InvoiceSummaryOut,
    LineItemOut,
    MatchedInvoiceSummary,
    ReviewHistoryOut,
    ReviewStatusUpdate,
    ValidationCheckOut,
    ValidationResultOut,
)
from app.services.duplicate_service import (
    detect_and_store_duplicates,
    normalize_invoice_number,
    normalize_vendor_name,
)
from app.services.file_security import render_preview_png, validate_and_store_upload
from app.services.processor import process_invoice_pipeline, run_validation_and_duplicates

router = APIRouter(prefix="/api/invoices", tags=["Invoices"])


def to_invoice_summary(invoice: Invoice) -> InvoiceSummaryOut:
    latest_ext = invoice.extraction_results[0] if invoice.extraction_results else None
    return InvoiceSummaryOut(
        id=invoice.id,
        original_filename=invoice.original_filename,
        mime_type=invoice.mime_type,
        file_size=invoice.file_size,
        page_count=invoice.page_count,
        processing_status=invoice.processing_status,
        review_status=invoice.review_status,
        needs_human_review=invoice.needs_human_review,
        review_reasons=invoice.review_reasons or [],
        vendor_name=invoice.vendor_name,
        invoice_number=invoice.invoice_number,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        currency=invoice.currency,
        po_number=invoice.po_number,
        grand_total=invoice.grand_total,
        is_human_corrected=invoice.is_human_corrected,
        validation_status=invoice.validation_status,
        duplicate_status=invoice.duplicate_status,
        error_message=invoice.error_message,
        extraction_method=latest_ext.extraction_method if latest_ext else None,
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


def to_invoice_detail(invoice: Invoice, db: Session) -> InvoiceDetailOut:
    latest_ext = invoice.extraction_results[0] if invoice.extraction_results else None
    latest_val = invoice.validation_results[0] if invoice.validation_results else None

    dup_outs: list[DuplicateMatchOut] = []
    for match in invoice.duplicate_matches:
        matched_inv = db.query(Invoice).filter(Invoice.id == match.matched_invoice_id).first()
        dup_outs.append(
            DuplicateMatchOut(
                id=match.id,
                invoice_id=match.invoice_id,
                matched_invoice_id=match.matched_invoice_id,
                match_type=match.match_type,
                match_reason=match.match_reason,
                matched_fields=match.matched_fields or [],
                confidence_note=match.confidence_note,
                created_at=match.created_at,
                matched_invoice=MatchedInvoiceSummary.model_validate(matched_inv) if matched_inv else None,
            )
        )

    val_out = None
    if latest_val:
        val_out = ValidationResultOut(
            id=latest_val.id,
            overall_status=latest_val.overall_status,
            tolerance_used=latest_val.tolerance_used,
            checks=[ValidationCheckOut.model_validate(c) for c in (latest_val.checks or [])],
            error_count=latest_val.error_count,
            warning_count=latest_val.warning_count,
            created_at=latest_val.created_at,
        )

    return InvoiceDetailOut(
        **to_invoice_summary(invoice).model_dump(),
        vendor_address=invoice.vendor_address,
        vendor_tax_id=invoice.vendor_tax_id,
        subtotal=invoice.subtotal,
        total_tax=invoice.total_tax,
        file_sha256=invoice.file_sha256,
        line_items=[LineItemOut.model_validate(li) for li in invoice.line_items],
        latest_extraction=ExtractionResultOut.model_validate(latest_ext) if latest_ext else None,
        latest_validation=val_out,
        duplicate_matches=dup_outs,
        review_history=[ReviewHistoryOut.model_validate(rh) for rh in invoice.review_history],
    )


def _get_invoice_or_404(db: Session, invoice_id: int) -> Invoice:
    inv = (
        db.query(Invoice)
        .options(
            joinedload(Invoice.line_items),
            joinedload(Invoice.extraction_results),
            joinedload(Invoice.validation_results),
            joinedload(Invoice.duplicate_matches),
            joinedload(Invoice.review_history),
        )
        .filter(Invoice.id == invoice_id)
        .first()
    )
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice #{invoice_id} not found.")
    return inv


@router.post("/upload", response_model=InvoiceDetailOut, status_code=status.HTTP_201_CREATED)
async def upload_invoice(
    file: UploadFile = File(...),
    auto_process: bool = Query(default=True, description="Automatically run extraction and validation after upload"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceDetailOut:
    """Upload a supplier invoice (PDF, JPG, JPEG, PNG), validate file safety, and optionally process it."""
    stored = await validate_and_store_upload(file, settings)

    invoice = Invoice(
        original_filename=stored["original_filename"],
        stored_filename=stored["stored_filename"],
        storage_path=stored["storage_path"],
        mime_type=stored["mime_type"],
        file_size=stored["file_size"],
        file_sha256=stored["file_sha256"],
        page_count=stored["page_count"],
        processing_status="uploaded",
        review_status="pending_review",
        needs_human_review=True,
        review_reasons=["Uploaded; awaiting processing and human review."],
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)

    if auto_process:
        process_invoice_pipeline(db, invoice, settings)

    loaded = _get_invoice_or_404(db, invoice.id)
    return to_invoice_detail(loaded, db)


@router.post("/{invoice_id}/process", response_model=InvoiceDetailOut)
def process_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceDetailOut:
    """Run or re-run document text extraction, structured AI/fallback extraction, validation, and duplicate detection."""
    invoice = _get_invoice_or_404(db, invoice_id)
    process_invoice_pipeline(db, invoice, settings)
    loaded = _get_invoice_or_404(db, invoice_id)
    return to_invoice_detail(loaded, db)


@router.get("", response_model=list[InvoiceSummaryOut])
def list_invoices(
    search: Optional[str] = Query(default=None, description="Search vendor, invoice number, PO, or filename"),
    processing_status: Optional[str] = Query(default=None),
    review_status: Optional[str] = Query(default=None),
    validation_status: Optional[str] = Query(default=None),
    duplicate_status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[InvoiceSummaryOut]:
    """List invoices and history with optional search and status filters."""
    query = db.query(Invoice).options(joinedload(Invoice.extraction_results))

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Invoice.vendor_name.ilike(term),
                Invoice.invoice_number.ilike(term),
                Invoice.po_number.ilike(term),
                Invoice.original_filename.ilike(term),
            )
        )
    if processing_status:
        vals = [v.strip() for v in processing_status.split(",") if v.strip()]
        query = query.filter(Invoice.processing_status.in_(vals) if len(vals) > 1 else Invoice.processing_status == vals[0])
    if review_status:
        vals = [v.strip() for v in review_status.split(",") if v.strip()]
        query = query.filter(Invoice.review_status.in_(vals) if len(vals) > 1 else Invoice.review_status == vals[0])
    if validation_status:
        vals = [v.strip() for v in validation_status.split(",") if v.strip()]
        query = query.filter(Invoice.validation_status.in_(vals) if len(vals) > 1 else Invoice.validation_status == vals[0])
    if duplicate_status:
        vals = [v.strip() for v in duplicate_status.split(",") if v.strip()]
        query = query.filter(Invoice.duplicate_status.in_(vals) if len(vals) > 1 else Invoice.duplicate_status == vals[0])

    invoices = query.order_by(Invoice.created_at.desc()).offset(offset).limit(limit).all()
    return [to_invoice_summary(inv) for inv in invoices]


@router.get("/{invoice_id}", response_model=InvoiceDetailOut)
def get_invoice_detail(invoice_id: int, db: Session = Depends(get_db)) -> InvoiceDetailOut:
    """Retrieve complete extracted details, validation results, duplicate matches, and review history."""
    invoice = _get_invoice_or_404(db, invoice_id)
    return to_invoice_detail(invoice, db)


@router.get("/{invoice_id}/preview")
def get_invoice_preview(
    invoice_id: int,
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
) -> Response:
    """Render a safe PNG preview of a PDF page or image without exposing upload paths publicly."""
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice #{invoice_id} not found.")
    png_bytes = render_preview_png(invoice.storage_path, invoice.mime_type, page=page)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=300",
        },
    )


@router.patch("/{invoice_id}", response_model=InvoiceDetailOut)
def update_invoice_fields(
    invoice_id: int,
    payload: InvoiceFieldsUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceDetailOut:
    """Save human clerk corrections to extracted invoice fields and line items, preserving audit history."""
    invoice = _get_invoice_or_404(db, invoice_id)

    scalar_fields = [
        "vendor_name",
        "vendor_address",
        "vendor_tax_id",
        "invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "po_number",
        "subtotal",
        "total_tax",
        "grand_total",
    ]
    changes: list[dict] = []
    update_data = payload.model_dump(exclude_unset=True)

    for field in scalar_fields:
        if field in update_data:
            new_val = update_data[field]
            if field == "currency" and isinstance(new_val, str):
                new_val = new_val.strip().upper() or None
            elif isinstance(new_val, str):
                new_val = new_val.strip() or None
            old_val = getattr(invoice, field)
            if old_val != new_val:
                changes.append({"field": field, "before": old_val, "after": new_val})
                setattr(invoice, field, new_val)

    invoice.normalized_vendor_name = normalize_vendor_name(invoice.vendor_name)
    invoice.normalized_invoice_number = normalize_invoice_number(invoice.invoice_number)

    if payload.line_items is not None:
        old_items = [
            {
                "description": li.description,
                "quantity": li.quantity,
                "unit_price": li.unit_price,
                "tax_rate": li.tax_rate,
                "line_total": li.line_total,
            }
            for li in invoice.line_items
        ]
        new_items = [li.model_dump() for li in payload.line_items]
        if old_items != new_items:
            changes.append({"field": "line_items", "before": old_items, "after": new_items})
            db.query(InvoiceLineItem).filter(InvoiceLineItem.invoice_id == invoice.id).delete(
                synchronize_session=False
            )
            for idx, item in enumerate(payload.line_items):
                db.add(
                    InvoiceLineItem(
                        invoice_id=invoice.id,
                        line_index=idx,
                        description=item.description.strip() if item.description else None,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        tax_rate=item.tax_rate,
                        line_total=item.line_total,
                        source="human_corrected",
                    )
                )

    if changes:
        invoice.is_human_corrected = True

    db.flush()
    db.refresh(invoice)
    run_validation_and_duplicates(db, invoice, settings)

    db.add(
        HumanReviewHistory(
            invoice_id=invoice.id,
            action="save_corrections",
            reviewer_name=payload.reviewer_name,
            previous_status=invoice.review_status,
            new_status=invoice.review_status,
            notes=payload.notes or (f"Saved {len(changes)} field correction(s)." if changes else "Saved review without field changes."),
            changes=changes,
        )
    )
    db.commit()

    loaded = _get_invoice_or_404(db, invoice_id)
    return to_invoice_detail(loaded, db)


@router.post("/{invoice_id}/validate", response_model=ValidationResultOut)
def validate_invoice_endpoint(
    invoice_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ValidationResultOut:
    """Re-run validation rules against the current invoice fields and line items."""
    invoice = _get_invoice_or_404(db, invoice_id)
    val_row, _ = run_validation_and_duplicates(db, invoice, settings)
    db.commit()
    return ValidationResultOut(
        id=val_row.id,
        overall_status=val_row.overall_status,
        tolerance_used=val_row.tolerance_used,
        checks=[ValidationCheckOut.model_validate(c) for c in (val_row.checks or [])],
        error_count=val_row.error_count,
        warning_count=val_row.warning_count,
        created_at=val_row.created_at,
    )


@router.post("/{invoice_id}/duplicates", response_model=list[DuplicateMatchOut])
def detect_duplicates_endpoint(
    invoice_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DuplicateMatchOut]:
    """Run duplicate invoice detection against all existing invoices."""
    invoice = _get_invoice_or_404(db, invoice_id)
    matches = detect_and_store_duplicates(db, invoice, tolerance=settings.validation_rounding_tolerance)
    db.commit()

    results: list[DuplicateMatchOut] = []
    for m in matches:
        matched_inv = db.query(Invoice).filter(Invoice.id == m.matched_invoice_id).first()
        results.append(
            DuplicateMatchOut(
                id=m.id,
                invoice_id=m.invoice_id,
                matched_invoice_id=m.matched_invoice_id,
                match_type=m.match_type,
                match_reason=m.match_reason,
                matched_fields=m.matched_fields or [],
                confidence_note=m.confidence_note,
                created_at=m.created_at,
                matched_invoice=MatchedInvoiceSummary.model_validate(matched_inv) if matched_inv else None,
            )
        )
    return results


@router.post("/{invoice_id}/review", response_model=InvoiceDetailOut)
def update_review_status(
    invoice_id: int,
    payload: ReviewStatusUpdate,
    db: Session = Depends(get_db),
) -> InvoiceDetailOut:
    """
    Record a human review action:
    - mark_reviewed -> review_status = 'reviewed'
    - mark_ready_for_approval -> review_status = 'ready_for_approval' (does NOT execute payment)
    - flag_for_review -> review_status = 'flagged'
    """
    invoice = _get_invoice_or_404(db, invoice_id)
    prev_status = invoice.review_status

    if payload.action == "mark_reviewed":
        invoice.review_status = "reviewed"
        invoice.needs_human_review = False
    elif payload.action == "mark_ready_for_approval":
        if invoice.processing_status == "failed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot mark a failed invoice as ready for approval. Correct or reprocess it first.",
            )
        invoice.review_status = "ready_for_approval"
        invoice.needs_human_review = False
    elif payload.action == "flag_for_review":
        invoice.review_status = "flagged"
        invoice.needs_human_review = True

    db.add(
        HumanReviewHistory(
            invoice_id=invoice.id,
            action=payload.action,
            reviewer_name=payload.reviewer_name,
            previous_status=prev_status,
            new_status=invoice.review_status,
            notes=payload.notes,
            changes=[],
        )
    )
    db.commit()

    loaded = _get_invoice_or_404(db, invoice_id)
    return to_invoice_detail(loaded, db)


@router.get("/{invoice_id}/history", response_model=list[ReviewHistoryOut])
def get_invoice_history(invoice_id: int, db: Session = Depends(get_db)) -> list[ReviewHistoryOut]:
    """Retrieve the chronological audit history of extraction, corrections, and review actions."""
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice #{invoice_id} not found.")
    rows = (
        db.query(HumanReviewHistory)
        .filter(HumanReviewHistory.invoice_id == invoice_id)
        .order_by(HumanReviewHistory.created_at.desc())
        .all()
    )
    return [ReviewHistoryOut.model_validate(r) for r in rows]
