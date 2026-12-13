from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Optional

from sqlalchemy.orm import Session

from app.models import DuplicateMatch, Invoice

LEGAL_SUFFIXES = {
    "ltd",
    "limited",
    "inc",
    "incorporated",
    "llc",
    "plc",
    "corp",
    "corporation",
    "co",
    "company",
    "llp",
    "gmbh",
    "pty",
    "pvt",
    "private",
    "services",
}


def normalize_vendor_name(name: Optional[str]) -> Optional[str]:
    """Normalize a vendor name for reliable duplicate matching."""
    if not name:
        return None
    cleaned = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    tokens = [t for t in cleaned.split() if t and t not in LEGAL_SUFFIXES]
    if not tokens:
        # If stripping suffixes left nothing, fall back to all alphanumeric tokens
        tokens = [t for t in cleaned.split() if t]
    result = " ".join(tokens).strip()
    return result or None


def normalize_invoice_number(inv_no: Optional[str]) -> Optional[str]:
    """Normalize invoice number by uppercasing and removing punctuation/spaces."""
    if not inv_no:
        return None
    cleaned = re.sub(r"[^A-Z0-9]", "", inv_no.upper()).strip()
    return cleaned or None


def _totals_close(a: Optional[float], b: Optional[float], tol: float = 0.02) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= tol


def _vendor_similarity(a: Optional[str], b: Optional[str]) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def detect_and_store_duplicates(db: Session, invoice: Invoice, tolerance: float = 0.02) -> list[DuplicateMatch]:
    """
    Detect exact and possible duplicate invoices against all other existing invoices in SQLite.
    Replaces previous DuplicateMatch rows for `invoice.id` and updates `invoice.duplicate_status`.
    Never auto-approves or auto-rejects an invoice.
    """
    invoice.normalized_vendor_name = normalize_vendor_name(invoice.vendor_name)
    invoice.normalized_invoice_number = normalize_invoice_number(invoice.invoice_number)

    # Clear prior duplicate rows for this invoice before recomputing
    db.query(DuplicateMatch).filter(DuplicateMatch.invoice_id == invoice.id).delete(synchronize_session=False)

    others = db.query(Invoice).filter(Invoice.id != invoice.id).order_by(Invoice.created_at.asc()).all()
    matches: list[DuplicateMatch] = []

    for other in others:
        other_norm_vendor = other.normalized_vendor_name or normalize_vendor_name(other.vendor_name)
        other_norm_inv = other.normalized_invoice_number or normalize_invoice_number(other.invoice_number)

        matched_fields: list[str] = []
        match_type: Optional[str] = None
        reasons: list[str] = []

        same_hash = bool(invoice.file_sha256 and other.file_sha256 and invoice.file_sha256 == other.file_sha256)
        same_norm_vendor = bool(
            invoice.normalized_vendor_name
            and other_norm_vendor
            and invoice.normalized_vendor_name == other_norm_vendor
        )
        vendor_sim = _vendor_similarity(invoice.normalized_vendor_name, other_norm_vendor)
        similar_vendor = vendor_sim >= 0.82
        same_inv_no = bool(
            invoice.normalized_invoice_number
            and other_norm_inv
            and invoice.normalized_invoice_number == other_norm_inv
        )
        same_date = bool(invoice.invoice_date and other.invoice_date and invoice.invoice_date == other.invoice_date)
        same_total = _totals_close(invoice.grand_total, other.grand_total, tol=tolerance)

        # Rule 1: Exact duplicate on normalized vendor + normalized invoice number
        if same_norm_vendor and same_inv_no:
            match_type = "exact_duplicate"
            matched_fields.extend(["normalized_vendor_name", "invoice_number"])
            if same_date:
                matched_fields.append("invoice_date")
            if same_total:
                matched_fields.append("grand_total")
            if same_hash:
                matched_fields.append("file_sha256")
            reasons.append(
                f"Normalized vendor name ('{invoice.vendor_name}') and invoice number ('{invoice.invoice_number}') "
                f"match existing invoice #{other.id} ('{other.original_filename}')."
            )

        # Rule 2: Identical file bytes (exact SHA-256) even if metadata differed or failed
        elif same_hash:
            match_type = "possible_duplicate"
            matched_fields.append("file_sha256")
            if same_norm_vendor:
                matched_fields.append("normalized_vendor_name")
            if same_inv_no:
                matched_fields.append("invoice_number")
            reasons.append(
                f"Uploaded file content (SHA-256) is byte-for-byte identical to existing invoice #{other.id} "
                f"('{other.original_filename}')."
            )

        # Rule 3: Same vendor + date + total when invoice number is missing or inconsistent
        elif same_norm_vendor and same_date and same_total:
            match_type = "possible_duplicate"
            matched_fields.extend(["normalized_vendor_name", "invoice_date", "grand_total"])
            if not invoice.invoice_number or not other.invoice_number:
                reasons.append(
                    f"Same vendor ('{invoice.vendor_name}'), invoice date ({invoice.invoice_date}), and grand total "
                    f"({invoice.grand_total:.2f}) as invoice #{other.id}, while invoice number is missing on one or both records."
                )
            else:
                reasons.append(
                    f"Same vendor ('{invoice.vendor_name}'), invoice date ({invoice.invoice_date}), and grand total "
                    f"({invoice.grand_total:.2f}) as invoice #{other.id}, despite differing invoice numbers "
                    f"('{invoice.invoice_number}' vs '{other.invoice_number}')."
                )

        # Rule 4: Fuzzy vendor similarity + exact invoice number (or same date + total)
        elif similar_vendor and same_inv_no:
            match_type = "possible_duplicate"
            matched_fields.extend(["vendor_similarity", "invoice_number"])
            if same_total:
                matched_fields.append("grand_total")
            reasons.append(
                f"Invoice number ('{invoice.invoice_number}') matches invoice #{other.id} and vendor names are "
                f"closely similar ('{invoice.vendor_name}' vs '{other.vendor_name}', similarity {vendor_sim:.0%})."
            )
        elif similar_vendor and same_date and same_total:
            match_type = "possible_duplicate"
            matched_fields.extend(["vendor_similarity", "invoice_date", "grand_total"])
            reasons.append(
                f"Invoice date ({invoice.invoice_date}) and grand total ({invoice.grand_total:.2f}) match invoice "
                f"#{other.id} with closely similar vendor name ('{invoice.vendor_name}' vs '{other.vendor_name}')."
            )

        # Rule 5: Same invoice number + same total + same date even if vendor failed OCR on one side
        elif same_inv_no and same_total and same_date:
            match_type = "possible_duplicate"
            matched_fields.extend(["invoice_number", "invoice_date", "grand_total"])
            reasons.append(
                f"Invoice number ('{invoice.invoice_number}'), date ({invoice.invoice_date}), and total "
                f"({invoice.grand_total:.2f}) match invoice #{other.id}."
            )

        if match_type:
            dm = DuplicateMatch(
                invoice_id=invoice.id,
                matched_invoice_id=other.id,
                match_type=match_type,
                match_reason=" ".join(reasons),
                matched_fields=matched_fields,
                confidence_note=(
                    "Human verification required. Do not approve or reject automatically based solely on automated matching."
                ),
            )
            db.add(dm)
            matches.append(dm)

    if any(m.match_type == "exact_duplicate" for m in matches):
        invoice.duplicate_status = "exact_duplicate"
    elif matches:
        invoice.duplicate_status = "possible_duplicate"
    else:
        invoice.duplicate_status = "none"

    db.flush()
    return matches
