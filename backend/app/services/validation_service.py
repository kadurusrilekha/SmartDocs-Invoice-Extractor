from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from app.models import ExtractionResult, Invoice

VALID_ISO_CURRENCIES = {
    "GBP",
    "USD",
    "EUR",
    "AUD",
    "CAD",
    "NZD",
    "CHF",
    "JPY",
    "INR",
    "SEK",
    "NOK",
    "DKK",
    "SGD",
    "AED",
    "ZAR",
    "HKD",
    "CNY",
}


def _dec(val: Optional[float]) -> Optional[Decimal]:
    if val is None:
        return None
    return Decimal(str(val))


def _q2(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _parse_iso_date(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    try:
        return datetime.strptime(val.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def validate_invoice_record(
    invoice: Invoice,
    latest_extraction: Optional[ExtractionResult],
    tolerance: float = 0.02,
) -> dict[str, Any]:
    """
    Run deterministic financial and structural validation checks on an invoice.
    Returns a dict suitable for persisting a ValidationResult record.
    """
    tol = Decimal(str(tolerance))
    checks: list[dict[str, Any]] = []

    # 1. Required fields check
    required_map = {
        "vendor_name": invoice.vendor_name,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date,
        "currency": invoice.currency,
        "grand_total": invoice.grand_total,
    }
    missing_required = [k for k, v in required_map.items() if v is None or (isinstance(v, str) and not v.strip())]
    if missing_required:
        checks.append(
            {
                "rule_id": "required_fields",
                "name": "Required Fields Check",
                "status": "error",
                "message": f"Missing required invoice field(s): {', '.join(missing_required)}.",
                "details": {"missing_fields": missing_required},
            }
        )
    else:
        checks.append(
            {
                "rule_id": "required_fields",
                "name": "Required Fields Check",
                "status": "pass",
                "message": "All required invoice fields (vendor, invoice number, invoice date, currency, grand total) are present.",
                "details": None,
            }
        )

    # 2. Date format and logical date checks
    inv_date = _parse_iso_date(invoice.invoice_date)
    due_date = _parse_iso_date(invoice.due_date)
    date_errors: list[str] = []
    date_warnings: list[str] = []

    if invoice.invoice_date and not inv_date:
        date_errors.append(f"Invoice date '{invoice.invoice_date}' is not a valid YYYY-MM-DD date.")
    if invoice.due_date and not due_date:
        date_errors.append(f"Due date '{invoice.due_date}' is not a valid YYYY-MM-DD date.")
    if inv_date and due_date and due_date < inv_date:
        date_errors.append(
            f"Due date ({due_date.isoformat()}) is earlier than invoice date ({inv_date.isoformat()})."
        )
    if inv_date and inv_date.year < 2000:
        date_warnings.append(f"Invoice date ({inv_date.isoformat()}) is unusually old.")
    if inv_date and (inv_date - date.today()).days > 30:
        date_warnings.append(f"Invoice date ({inv_date.isoformat()}) is more than 30 days in the future.")

    if date_errors:
        checks.append(
            {
                "rule_id": "date_logic",
                "name": "Date Format & Logical Sequence",
                "status": "error",
                "message": " ".join(date_errors),
                "details": {"invoice_date": invoice.invoice_date, "due_date": invoice.due_date},
            }
        )
    elif date_warnings:
        checks.append(
            {
                "rule_id": "date_logic",
                "name": "Date Format & Logical Sequence",
                "status": "warning",
                "message": " ".join(date_warnings),
                "details": {"invoice_date": invoice.invoice_date, "due_date": invoice.due_date},
            }
        )
    elif not invoice.invoice_date:
        checks.append(
            {
                "rule_id": "date_logic",
                "name": "Date Format & Logical Sequence",
                "status": "warning",
                "message": "Cannot verify date sequence because invoice date is missing.",
                "details": None,
            }
        )
    else:
        checks.append(
            {
                "rule_id": "date_logic",
                "name": "Date Format & Logical Sequence",
                "status": "pass",
                "message": "Date formats and logical ordering are valid.",
                "details": {"invoice_date": invoice.invoice_date, "due_date": invoice.due_date},
            }
        )

    # 3. Line-item arithmetic checks
    line_items = invoice.line_items or []
    line_mismatches: list[dict[str, Any]] = []
    tax_inclusive_notes: list[str] = []
    if not line_items:
        checks.append(
            {
                "rule_id": "line_item_arithmetic",
                "name": "Line-Item Arithmetic Verification",
                "status": "warning",
                "message": "No line items were extracted; cannot verify line-item arithmetic.",
                "details": None,
            }
        )
    else:
        for item in line_items:
            qty = _dec(item.quantity)
            unit = _dec(item.unit_price)
            total = _dec(item.line_total)
            rate = _dec(item.tax_rate)
            if qty is not None and unit is not None and total is not None:
                expected_net = qty * unit
                diff_net = abs(expected_net - total)
                if diff_net > tol:
                    if rate is not None:
                        expected_gross = expected_net * (Decimal("1") + rate / Decimal("100"))
                        if abs(expected_gross - total) <= tol:
                            tax_inclusive_notes.append(
                                f"Line {item.line_index + 1} ({item.description or 'item'}) total appears tax-inclusive."
                            )
                            continue
                    line_mismatches.append(
                        {
                            "line_index": item.line_index + 1,
                            "description": item.description,
                            "expected": _q2(expected_net),
                            "actual": _q2(total),
                            "difference": _q2(total - expected_net),
                        }
                    )
        if line_mismatches:
            desc_list = "; ".join(
                f"Line {m['line_index']} ({m['description'] or 'unnamed'}): expected {m['expected']:.2f}, got {m['actual']:.2f}"
                for m in line_mismatches
            )
            checks.append(
                {
                    "rule_id": "line_item_arithmetic",
                    "name": "Line-Item Arithmetic Verification",
                    "status": "error",
                    "message": f"Line-item quantity x unit price mismatch (tolerance {float(tol):.2f}): {desc_list}.",
                    "details": {"mismatches": line_mismatches},
                }
            )
        elif tax_inclusive_notes:
            checks.append(
                {
                    "rule_id": "line_item_arithmetic",
                    "name": "Line-Item Arithmetic Verification",
                    "status": "warning",
                    "message": " ".join(tax_inclusive_notes),
                    "details": None,
                }
            )
        else:
            checks.append(
                {
                    "rule_id": "line_item_arithmetic",
                    "name": "Line-Item Arithmetic Verification",
                    "status": "pass",
                    "message": f"All {len(line_items)} line item(s) match quantity x unit price within +/-{float(tol):.2f}.",
                    "details": None,
                }
            )

    # 4. Subtotal verification
    line_totals = [_dec(i.line_total) for i in line_items if i.line_total is not None]
    subtotal_dec = _dec(invoice.subtotal)
    if line_totals and subtotal_dec is not None:
        line_sum = sum(line_totals, Decimal("0"))
        diff = abs(line_sum - subtotal_dec)
        if diff > tol:
            checks.append(
                {
                    "rule_id": "subtotal_check",
                    "name": "Subtotal Verification",
                    "status": "error",
                    "message": (
                        f"Sum of line item totals ({_q2(line_sum):.2f}) does not match extracted subtotal "
                        f"({_q2(subtotal_dec):.2f}); difference is {_q2(diff):.2f}."
                    ),
                    "details": {"line_items_sum": _q2(line_sum), "subtotal": _q2(subtotal_dec)},
                }
            )
        else:
            checks.append(
                {
                    "rule_id": "subtotal_check",
                    "name": "Subtotal Verification",
                    "status": "pass",
                    "message": f"Sum of line items ({_q2(line_sum):.2f}) matches subtotal ({_q2(subtotal_dec):.2f}).",
                    "details": None,
                }
            )
    else:
        checks.append(
            {
                "rule_id": "subtotal_check",
                "name": "Subtotal Verification",
                "status": "warning",
                "message": "Insufficient data (missing subtotal or line totals) to verify subtotal against line items.",
                "details": None,
            }
        )

    # 5. Tax calculation verification
    total_tax_dec = _dec(invoice.total_tax)
    items_with_tax = [i for i in line_items if i.line_total is not None and i.tax_rate is not None]
    if total_tax_dec is not None and total_tax_dec < Decimal("0"):
        checks.append(
            {
                "rule_id": "tax_calculation",
                "name": "Tax Calculation Verification",
                "status": "error",
                "message": f"Total tax cannot be negative ({_q2(total_tax_dec):.2f}).",
                "details": None,
            }
        )
    elif line_items and len(items_with_tax) == len(line_items) and total_tax_dec is not None:
        expected_tax = sum(
            (_dec(i.line_total) * _dec(i.tax_rate) / Decimal("100") for i in items_with_tax),
            Decimal("0"),
        )
        diff = abs(expected_tax - total_tax_dec)
        if diff > tol:
            checks.append(
                {
                    "rule_id": "tax_calculation",
                    "name": "Tax Calculation Verification",
                    "status": "error",
                    "message": (
                        f"Computed tax from line item tax rates ({_q2(expected_tax):.2f}) disagrees with "
                        f"extracted total tax ({_q2(total_tax_dec):.2f}) by {_q2(diff):.2f}."
                    ),
                    "details": {"expected_tax": _q2(expected_tax), "actual_tax": _q2(total_tax_dec)},
                }
            )
        else:
            checks.append(
                {
                    "rule_id": "tax_calculation",
                    "name": "Tax Calculation Verification",
                    "status": "pass",
                    "message": f"Tax calculation matches line-level tax rates ({_q2(total_tax_dec):.2f}).",
                    "details": None,
                }
            )
    else:
        checks.append(
            {
                "rule_id": "tax_calculation",
                "name": "Tax Calculation Verification",
                "status": "warning",
                "message": "Insufficient tax rate breakdown to independently verify total tax calculation.",
                "details": None,
            }
        )

    # 6. Grand total verification
    grand_dec = _dec(invoice.grand_total)
    if grand_dec is not None and subtotal_dec is not None:
        tax_component = total_tax_dec if total_tax_dec is not None else Decimal("0")
        expected_grand = subtotal_dec + tax_component
        diff = abs(expected_grand - grand_dec)
        if diff > tol:
            checks.append(
                {
                    "rule_id": "grand_total_check",
                    "name": "Grand Total Verification",
                    "status": "error",
                    "message": (
                        f"Subtotal ({_q2(subtotal_dec):.2f}) + Total Tax ({_q2(tax_component):.2f}) = "
                        f"{_q2(expected_grand):.2f}, which differs from Grand Total ({_q2(grand_dec):.2f}) by {_q2(diff):.2f}."
                    ),
                    "details": {
                        "expected_grand_total": _q2(expected_grand),
                        "actual_grand_total": _q2(grand_dec),
                        "difference": _q2(grand_dec - expected_grand),
                    },
                }
            )
        else:
            checks.append(
                {
                    "rule_id": "grand_total_check",
                    "name": "Grand Total Verification",
                    "status": "pass",
                    "message": f"Grand total ({_q2(grand_dec):.2f}) matches subtotal + total tax within tolerance.",
                    "details": None,
                }
            )
    elif grand_dec is not None and line_totals:
        tax_component = total_tax_dec if total_tax_dec is not None else Decimal("0")
        expected_grand = sum(line_totals, Decimal("0")) + tax_component
        diff = abs(expected_grand - grand_dec)
        if diff > tol:
            checks.append(
                {
                    "rule_id": "grand_total_check",
                    "name": "Grand Total Verification",
                    "status": "error",
                    "message": (
                        f"Sum of line items + tax ({_q2(expected_grand):.2f}) does not match Grand Total ({_q2(grand_dec):.2f})."
                    ),
                    "details": {"expected_grand_total": _q2(expected_grand), "actual_grand_total": _q2(grand_dec)},
                }
            )
        else:
            checks.append(
                {
                    "rule_id": "grand_total_check",
                    "name": "Grand Total Verification",
                    "status": "pass",
                    "message": "Grand total matches sum of line items + tax.",
                    "details": None,
                }
            )
    else:
        checks.append(
            {
                "rule_id": "grand_total_check",
                "name": "Grand Total Verification",
                "status": "error" if grand_dec is None else "warning",
                "message": "Cannot verify grand total because grand total or subtotal/line items are missing.",
                "details": None,
            }
        )

    # 7. Currency consistency
    curr = (invoice.currency or "").strip().upper()
    raw_text = (latest_extraction.raw_text if latest_extraction else "") or ""
    symbol_currencies: set[str] = set()
    for iso_code in VALID_ISO_CURRENCIES:
        if re.search(rf"\b{iso_code}\b", raw_text, re.IGNORECASE):
            symbol_currencies.add(iso_code)
    if "£" in raw_text:
        symbol_currencies.add("GBP")
    if "€" in raw_text:
        symbol_currencies.add("EUR")
    if "₹" in raw_text:
        symbol_currencies.add("INR")
    if "¥" in raw_text and "CNY" not in symbol_currencies:
        symbol_currencies.add("JPY")
    if "$" in raw_text and not (symbol_currencies & {"AUD", "CAD", "NZD", "SGD", "HKD"}):
        symbol_currencies.add("USD")

    if not curr:
        checks.append(
            {
                "rule_id": "currency_consistency",
                "name": "Currency Consistency",
                "status": "error",
                "message": "Currency is missing or could not be identified.",
                "details": None,
            }
        )
    elif curr not in VALID_ISO_CURRENCIES:
        checks.append(
            {
                "rule_id": "currency_consistency",
                "name": "Currency Consistency",
                "status": "warning",
                "message": f"Currency code '{curr}' is not in the standard recognized currency list.",
                "details": {"currency": curr},
            }
        )
    elif len(symbol_currencies) > 1 or (symbol_currencies and curr not in symbol_currencies):
        checks.append(
            {
                "rule_id": "currency_consistency",
                "name": "Currency Consistency",
                "status": "warning",
                "message": (
                    f"Document text mentions currency indicators {sorted(symbol_currencies)} while extracted currency is '{curr}'."
                ),
                "details": {"detected_in_text": sorted(symbol_currencies), "extracted": curr},
            }
        )
    else:
        checks.append(
            {
                "rule_id": "currency_consistency",
                "name": "Currency Consistency",
                "status": "pass",
                "message": f"Currency '{curr}' is valid and consistent across the document.",
                "details": None,
            }
        )

    # 8. Missing or unreadable information / OCR quality warnings
    missing_optional = [
        name
        for name, val in (
            ("vendor_address", invoice.vendor_address),
            ("vendor_tax_id", invoice.vendor_tax_id),
            ("due_date", invoice.due_date),
            ("po_number", invoice.po_number),
            ("subtotal", invoice.subtotal),
            ("total_tax", invoice.total_tax),
        )
        if val is None or (isinstance(val, str) and not val.strip())
    ]
    ocr_warnings = list(latest_extraction.ocr_warnings) if latest_extraction else []
    if latest_extraction and not latest_extraction.schema_valid:
        checks.append(
            {
                "rule_id": "readability_and_completeness",
                "name": "Readability & Missing Metadata Check",
                "status": "error",
                "message": "Structured extraction failed schema validation; document could not be reliably parsed.",
                "details": {"ocr_warnings": ocr_warnings, "missing_optional": missing_optional},
            }
        )
    elif ocr_warnings or missing_optional:
        parts: list[str] = []
        if missing_optional:
            parts.append(f"Missing optional/supporting fields: {', '.join(missing_optional)}.")
        if ocr_warnings:
            parts.extend(ocr_warnings)
        checks.append(
            {
                "rule_id": "readability_and_completeness",
                "name": "Readability & Missing Metadata Check",
                "status": "warning",
                "message": " ".join(parts),
                "details": {"ocr_warnings": ocr_warnings, "missing_optional": missing_optional},
            }
        )
    else:
        checks.append(
            {
                "rule_id": "readability_and_completeness",
                "name": "Readability & Missing Metadata Check",
                "status": "pass",
                "message": "Document text is clear and all supporting metadata fields are present.",
                "details": None,
            }
        )

    error_count = sum(1 for c in checks if c["status"] == "error")
    warning_count = sum(1 for c in checks if c["status"] == "warning")
    overall_status = "error" if error_count > 0 else ("warning" if warning_count > 0 else "valid")

    return {
        "overall_status": overall_status,
        "tolerance_used": tolerance,
        "checks": checks,
        "error_count": error_count,
        "warning_count": warning_count,
    }
