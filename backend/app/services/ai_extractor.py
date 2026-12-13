from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import httpx
from openai import BadRequestError, NotFoundError, OpenAI
from pydantic import ValidationError

from app.config import Settings
from app.schemas import ExtractedInvoiceSchema, ExtractedLineItemSchema

logger = logging.getLogger(__name__)

EXTRACTION_FIELDS = [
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

SYSTEM_PROMPT = """You are a financial document extraction assistant for a city council accounts department.
Extract structured invoice data strictly from the provided document text.

CRITICAL RULES:
1. Return ONLY valid JSON matching the requested structure.
2. NEVER invent, guess, or fabricate missing values. Use null if a field is not present or unreadable.
3. Dates must be formatted as ISO YYYY-MM-DD when clearly parseable; otherwise null.
4. Currency must be a 3-letter ISO-4217 code (e.g. GBP, USD, EUR, INR) when identifiable; otherwise null.
5. Numeric amounts (quantity, unit_price, tax_rate, line_total, subtotal, total_tax, grand_total) must be plain numbers without currency symbols. tax_rate should be a percentage number (e.g. 20 for 20%).
6. For field_confidences, only supply a number between 0.0 and 1.0 if you have a genuine basis from text or OCR uncertainty; if exact numeric confidence is not measurable from text alone, use null. Do NOT fabricate uniform high scores across all fields.

Expected JSON structure:
{
  "vendor_name": string | null,
  "vendor_address": string | null,
  "vendor_tax_id": string | null,
  "invoice_number": string | null,
  "invoice_date": string | null,
  "due_date": string | null,
  "currency": string | null,
  "po_number": string | null,
  "line_items": [
    {
      "description": string | null,
      "quantity": number | null,
      "unit_price": number | null,
      "tax_rate": number | null,
      "line_total": number | null
    }
  ],
  "subtotal": number | null,
  "total_tax": number | null,
  "grand_total": number | null,
  "field_confidences": {
    "vendor_name": number | null,
    "vendor_address": number | null,
    "vendor_tax_id": number | null,
    "invoice_number": number | null,
    "invoice_date": number | null,
    "due_date": number | null,
    "currency": number | null,
    "po_number": number | null,
    "subtotal": number | null,
    "total_tax": number | null,
    "grand_total": number | null
  },
  "extraction_notes": [string]
}"""


@dataclass
class ExtractionOutcome:
    extraction_method: str  # llm_groq | llm_openai | llm_gemini | llm_openai_compatible | fallback_rule_based
    ai_provider: Optional[str]
    ai_model: Optional[str]
    schema_valid: bool
    extracted: ExtractedInvoiceSchema
    raw_extracted_json: dict[str, Any]
    field_confidences: dict[str, Optional[float]]
    extraction_notes: list[str]


KNOWN_ISO_CURRENCIES = (
    "GBP",
    "USD",
    "EUR",
    "INR",
    "AUD",
    "CAD",
    "NZD",
    "CHF",
    "JPY",
    "SEK",
    "NOK",
    "DKK",
    "SGD",
    "AED",
    "ZAR",
    "HKD",
    "CNY",
)

CURRENCY_TOKEN_PATTERN = (
    r"(?:[£$€₹¥]|(?:GBP|USD|EUR|INR|AUD|CAD|NZD|CHF|JPY|SEK|NOK|DKK|SGD|AED|ZAR|HKD|CNY|RS\.?))"
)
AMOUNT_VALUE_PATTERN = rf"(?:{CURRENCY_TOKEN_PATTERN}\s*)?\d[\d,]*(?:\.\d{{1,2}})?(?:\s*{CURRENCY_TOKEN_PATTERN})?"

NON_CHAT_MODEL_MARKERS = (
    "whisper",
    "orpheus",
    "prompt-guard",
    "safeguard",
    "tts",
    "stt",
    "guard",
    "embedding",
    "rerank",
    "moderation",
)


def _sanitize_confidences(raw_conf: dict[str, Any] | None) -> dict[str, Optional[float]]:
    sanitized: dict[str, Optional[float]] = {field: None for field in EXTRACTION_FIELDS}
    if not isinstance(raw_conf, dict):
        return sanitized
    for field in EXTRACTION_FIELDS:
        val = raw_conf.get(field)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and 0.0 <= float(val) <= 1.0:
            sanitized[field] = round(float(val), 4)
    return sanitized


def _parse_number(raw: str | None) -> Optional[float]:
    if not raw:
        return None
    cleaned = raw.strip()
    cleaned = re.sub(rf"^\s*{CURRENCY_TOKEN_PATTERN}\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(rf"\s*{CURRENCY_TOKEN_PATTERN}\s*$", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[£$€₹¥,\s]", "", cleaned)
    cleaned = cleaned.rstrip("%")
    try:
        return float(cleaned)
    except ValueError:
        return None


def normalize_date_string(raw: str | None) -> Optional[str]:
    """Parse common invoice date formats into ISO YYYY-MM-DD."""
    if not raw:
        return None
    text = raw.strip()
    text = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", text, flags=re.IGNORECASE)
    formats = [
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%Y/%m/%d",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%m/%d/%Y",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _detect_currency(text: str) -> Optional[str]:
    for code in KNOWN_ISO_CURRENCIES:
        if re.search(rf"\b{code}\b", text, re.IGNORECASE):
            return code
    if "₹" in text or re.search(r"\bRs\.?\s*\d", text, re.IGNORECASE):
        return "INR"
    if "£" in text:
        return "GBP"
    if "€" in text:
        return "EUR"
    if "$" in text:
        return "USD"
    if "¥" in text:
        return "JPY"
    return None


def _extract_label_value(lines: list[str], patterns: list[str]) -> Optional[str]:
    for idx, line in enumerate(lines):
        for pattern in patterns:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                val = match.group(1).strip(" :-#\t")
                if val:
                    return val
                if idx + 1 < len(lines) and lines[idx + 1].strip():
                    return lines[idx + 1].strip()
    return None


def _extract_amount_value(lines: list[str], label_patterns: list[str]) -> Optional[float]:
    next_line_amount_re = re.compile(rf"^{AMOUNT_VALUE_PATTERN}$", re.IGNORECASE)
    for idx, line in enumerate(lines):
        for pattern in label_patterns:
            match = re.match(pattern, line.strip(), re.IGNORECASE)
            if match:
                inline_val = (match.group(1) or "").strip()
                if inline_val:
                    parsed = _parse_number(inline_val)
                    if parsed is not None:
                        return parsed
                if idx + 1 < len(lines):
                    next_line = lines[idx + 1].strip()
                    if next_line_amount_re.match(next_line):
                        return _parse_number(next_line)
    return None


def _parse_line_items_fallback(lines: list[str]) -> list[ExtractedLineItemSchema]:
    items: list[ExtractedLineItemSchema] = []

    # Pattern 1: Single-line row e.g. "Road Markings Paint   4   125.00   20%   500.00"
    row_with_tax = re.compile(
        rf"^(?P<desc>[A-Za-z0-9][A-Za-z0-9\s,&()./\-]{{2,}}?)\s+"
        rf"(?P<qty>\d+(?:\.\d+)?)\s+"
        rf"(?:{CURRENCY_TOKEN_PATTERN}\s*)?(?P<unit>\d[\d,]*\.\d{{2}})\s+"
        rf"(?P<tax>\d+(?:\.\d+)?)\s*%\s+"
        rf"(?:{CURRENCY_TOKEN_PATTERN}\s*)?(?P<total>\d[\d,]*\.\d{{2}})$",
        re.IGNORECASE,
    )
    row_no_tax = re.compile(
        rf"^(?P<desc>[A-Za-z0-9][A-Za-z0-9\s,&()./\-]{{2,}}?)\s+"
        rf"(?P<qty>\d+(?:\.\d+)?)\s+"
        rf"(?:{CURRENCY_TOKEN_PATTERN}\s*)?(?P<unit>\d[\d,]*\.\d{{2}})\s+"
        rf"(?:{CURRENCY_TOKEN_PATTERN}\s*)?(?P<total>\d[\d,]*\.\d{{2}})$",
        re.IGNORECASE,
    )

    skip_prefixes = ("subtotal", "sub-total", "total tax", "vat", "tax ", "grand total", "total due", "amount due")

    for line in lines:
        lower = line.lower().strip()
        if any(lower.startswith(prefix) for prefix in skip_prefixes):
            continue
        m = row_with_tax.match(line.strip())
        if m:
            items.append(
                ExtractedLineItemSchema(
                    description=m.group("desc").strip(),
                    quantity=_parse_number(m.group("qty")),
                    unit_price=_parse_number(m.group("unit")),
                    tax_rate=_parse_number(m.group("tax")),
                    line_total=_parse_number(m.group("total")),
                )
            )
            continue
        m2 = row_no_tax.match(line.strip())
        if m2:
            items.append(
                ExtractedLineItemSchema(
                    description=m2.group("desc").strip(),
                    quantity=_parse_number(m2.group("qty")),
                    unit_price=_parse_number(m2.group("unit")),
                    tax_rate=None,
                    line_total=_parse_number(m2.group("total")),
                )
            )

    if items:
        return items

    # Pattern 2: Stacked cell-per-line PDF table layout
    # e.g. Description \n Qty \n Unit Price \n Tax \n Line Total \n <desc> \n <qty> \n <unit> \n <tax%> \n <total>
    header_idx = None
    has_tax_col = False
    for idx in range(len(lines) - 3):
        window = " ".join(l.lower() for l in lines[idx : idx + 6])
        if "description" in lines[idx].lower() and ("qty" in window or "quantity" in window) and ("unit price" in window or "price" in window):
            header_idx = idx
            has_tax_col = "tax" in window or "vat" in window
            break

    if header_idx is not None:
        cursor = header_idx + 1
        while cursor < len(lines) and any(
            kw in lines[cursor].lower()
            for kw in ("qty", "quantity", "unit price", "rate", "tax", "vat", "line total", "total", "amount")
        ):
            cursor += 1

        step = 5 if has_tax_col else 4
        while cursor + step - 1 < len(lines):
            desc_line = lines[cursor].strip()
            if any(desc_line.lower().startswith(p) for p in ("subtotal", "sub-total", "total tax", "vat", "grand total", "amount due", "notes", "payment")):
                break
            qty_val = _parse_number(lines[cursor + 1])
            unit_val = _parse_number(lines[cursor + 2])
            if has_tax_col:
                tax_val = _parse_number(lines[cursor + 3])
                total_val = _parse_number(lines[cursor + 4])
            else:
                tax_val = None
                total_val = _parse_number(lines[cursor + 3])

            if desc_line and qty_val is not None and unit_val is not None and total_val is not None:
                items.append(
                    ExtractedLineItemSchema(
                        description=desc_line,
                        quantity=qty_val,
                        unit_price=unit_val,
                        tax_rate=tax_val,
                        line_total=total_val,
                    )
                )
                cursor += step
            else:
                break

    return items


def fallback_rule_based_extract(
    raw_text: str,
    unavailable_reason: Optional[str] = None,
) -> ExtractionOutcome:
    """
    Deterministic rule-based fallback extractor used when no AI provider is configured
    or when the configured AI provider is genuinely unavailable.
    Explicitly records that AI extraction did not run and sets all confidences to None ('Not available').
    """
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    primary_note = (
        unavailable_reason
        or "Fallback rule-based extraction was used because no AI LLM API key is configured. AI extraction did NOT run."
    )
    notes = [
        primary_note,
        "Field confidence scores are not available for rule-based extraction.",
    ]

    vendor_name = _extract_label_value(
        lines,
        [
            r"^(?:vendor|supplier|from|billed\s*by|company)\s*[:\-]\s*(.+)$",
        ],
    )
    if not vendor_name and lines:
        for candidate in lines[:5]:
            lower = candidate.lower()
            if not any(
                skip in lower
                for skip in ("invoice", "tax invoice", "bill to", "ship to", "page ", "date", "po ", "vat")
            ) and len(candidate) >= 3:
                vendor_name = candidate
                break

    vendor_address = _extract_label_value(
        lines,
        [r"^(?:vendor\s*address|supplier\s*address|address)\s*[:\-]\s*(.+)$"],
    )
    if not vendor_address and vendor_name and vendor_name in lines[:6]:
        v_idx = lines.index(vendor_name)
        addr_parts: list[str] = []
        for follow in lines[v_idx + 1 : v_idx + 4]:
            low = follow.lower()
            if any(
                stop in low
                for stop in ("vat", "tax id", "ein", "abn", "invoice", "bill to", "email", "tel", "phone", "date")
            ):
                break
            addr_parts.append(follow)
        if addr_parts:
            vendor_address = ", ".join(addr_parts)

    vendor_tax_id = _extract_label_value(
        lines,
        [
            r"(?:vendor\s*)?(?:tax\s*id|vat\s*(?:reg(?:istration)?|no|number|#)|abn|ein|gstin|gst\s*(?:no|number|id)?)\s*[:\-#]?\s*([A-Z0-9\-]{5,30})",
        ],
    )

    invoice_number = _extract_label_value(
        lines,
        [
            r"(?:invoice\s*(?:no|number|#)|inv\s*(?:no|#))\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/]{1,40})",
        ],
    )

    raw_inv_date = _extract_label_value(
        lines,
        [
            r"(?:invoice\s*date|date\s*of\s*issue|issue\s*date)\s*[:\-]\s*(.+)$",
        ],
    )
    invoice_date = normalize_date_string(raw_inv_date)

    raw_due_date = _extract_label_value(
        lines,
        [
            r"(?:due\s*date|payment\s*due|pay\s*by)\s*[:\-]\s*(.+)$",
        ],
    )
    due_date = normalize_date_string(raw_due_date)

    po_number = _extract_label_value(
        lines,
        [
            r"(?:purchase\s*order(?:\s*no|\s*number|#)?|p\.?o\.?\s*(?:no|number|#)?)\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/]{1,40})",
        ],
    )

    currency = _extract_label_value(lines, [r"^currency\s*[:\-]\s*([A-Z]{3})\b"]) or _detect_currency(raw_text)
    if currency:
        currency = currency.upper()

    subtotal_val = _extract_amount_value(
        lines,
        [rf"^(?:subtotal|sub-total|sub\s*total|net\s*total|net\s*amount|taxable\s*amount)\s*[:\-]?\s*({AMOUNT_VALUE_PATTERN})?$"],
    )
    total_tax_val = _extract_amount_value(
        lines,
        [
            rf"^(?:total\s*tax|total\s*vat|total\s*gst|vat(?:\s*@\s*\d+(?:\.\d+)?%)?|gst(?:\s*\(\d+(?:\.\d+)?%\))?|tax\s*total|tax(?:\s*\(\d+(?:\.\d+)?%\))?)\s*[:\-]?\s*({AMOUNT_VALUE_PATTERN})?$"
        ],
    )
    grand_total_val = _extract_amount_value(
        lines,
        [rf"^(?:grand\s*total|total\s*due|amount\s*due|balance\s*due|total\s*payable|invoice\s*total|total\s*amount)\s*[:\-]?\s*({AMOUNT_VALUE_PATTERN})?$"],
    )

    line_items = _parse_line_items_fallback(lines)

    extracted = ExtractedInvoiceSchema(
        vendor_name=vendor_name,
        vendor_address=vendor_address,
        vendor_tax_id=vendor_tax_id,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        currency=currency,
        po_number=po_number,
        line_items=line_items,
        subtotal=subtotal_val,
        total_tax=total_tax_val,
        grand_total=grand_total_val,
        field_confidences={field: None for field in EXTRACTION_FIELDS},
        extraction_notes=notes,
    )

    return ExtractionOutcome(
        extraction_method="fallback_rule_based",
        ai_provider=None,
        ai_model=None,
        schema_valid=True,
        extracted=extracted,
        raw_extracted_json=extracted.model_dump(),
        field_confidences={field: None for field in EXTRACTION_FIELDS},
        extraction_notes=notes,
    )


def _parse_llm_json(content: str) -> dict[str, Any]:
    """Parse JSON returned by an LLM, stripping optional reasoning tags or markdown fences."""
    text = (content or "").strip()
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    if not text:
        return {}
    return json.loads(text)


def _discover_available_chat_model(
    api_key: str,
    base_url: Optional[str],
    failed_model: str,
    preferred_models: tuple[str, ...],
    timeout_seconds: int,
) -> Optional[str]:
    """Query the provider's /models endpoint to find an accessible chat completion model."""
    try:
        client = OpenAI(api_key=api_key, base_url=base_url, timeout=min(timeout_seconds, 15))
        models_resp = client.models.list()
        available_ids = [
            m.id
            for m in (models_resp.data or [])
            if getattr(m, "id", None)
            and m.id != failed_model
            and not any(marker in m.id.lower() for marker in NON_CHAT_MODEL_MARKERS)
        ]
        if not available_ids:
            return None
        for candidate in preferred_models:
            if candidate in available_ids:
                return candidate
        return available_ids[0]
    except Exception as exc:
        logger.warning("Failed to list available models (%s).", type(exc).__name__)
        return None


def _call_openai_style(
    raw_text: str,
    api_key: str,
    model: str,
    base_url: Optional[str],
    timeout_seconds: int,
) -> dict[str, Any]:
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_seconds)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Extract invoice fields from the following document text:\n\n{raw_text}"},
    ]
    try:
        response = client.chat.completions.create(
            model=model,
            temperature=0.0,
            response_format={"type": "json_object"},
            messages=messages,
        )
    except BadRequestError as exc:
        if "response_format" in str(exc).lower() or "json" in str(exc).lower():
            response = client.chat.completions.create(
                model=model,
                temperature=0.0,
                messages=messages,
            )
        else:
            raise
    content = response.choices[0].message.content or "{}"
    return _parse_llm_json(content)


def _call_gemini(raw_text: str, api_key: str, model: str, timeout_seconds: int) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [
            {
                "role": "user",
                "parts": [{"text": f"Extract invoice fields from the following document text:\n\n{raw_text}"}],
            }
        ],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        },
    }
    with httpx.Client(timeout=timeout_seconds) as client:
        resp = client.post(url, headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=payload)
        resp.raise_for_status()
        data = resp.json()

    text = (
        data.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "{}")
    )
    return _parse_llm_json(text)


def extract_structured_invoice(raw_text: str, settings: Settings) -> ExtractionOutcome:
    """
    Extract structured invoice fields using the configured LLM provider,
    or clearly labelled rule-based fallback if no API key is configured.
    """
    if not raw_text or not raw_text.strip():
        empty_schema = ExtractedInvoiceSchema(
            field_confidences={field: None for field in EXTRACTION_FIELDS},
            extraction_notes=["No readable document text was available for structured extraction."],
        )
        return ExtractionOutcome(
            extraction_method="fallback_rule_based",
            ai_provider=None,
            ai_model=None,
            schema_valid=False,
            extracted=empty_schema,
            raw_extracted_json=empty_schema.model_dump(),
            field_confidences={field: None for field in EXTRACTION_FIELDS},
            extraction_notes=empty_schema.extraction_notes,
        )

    provider, api_key, model, base_url = settings.resolve_llm_config()
    if provider == "none" or not api_key:
        return fallback_rule_based_extract(raw_text)

    method_name = f"llm_{provider}"
    used_model = model
    extra_notes: list[str] = []
    try:
        if provider in {"groq", "openai", "openai_compatible"}:
            default_model = settings.groq_default_model if provider == "groq" else "gpt-4o-mini"
            used_model = model or default_model
            try:
                raw_json = _call_openai_style(
                    raw_text=raw_text,
                    api_key=api_key,
                    model=used_model,
                    base_url=base_url,
                    timeout_seconds=settings.llm_timeout_seconds,
                )
            except NotFoundError:
                alt_model = _discover_available_chat_model(
                    api_key=api_key,
                    base_url=base_url,
                    failed_model=used_model,
                    preferred_models=settings.groq_fallback_models,
                    timeout_seconds=settings.llm_timeout_seconds,
                )
                if not alt_model:
                    raise
                logger.warning(
                    "Model '%s' not found on '%s'; retrying with available model '%s'.",
                    used_model,
                    provider,
                    alt_model,
                )
                extra_notes.append(
                    f"Configured model '{used_model}' was unavailable for this API key; used '{alt_model}' instead."
                )
                used_model = alt_model
                raw_json = _call_openai_style(
                    raw_text=raw_text,
                    api_key=api_key,
                    model=used_model,
                    base_url=base_url,
                    timeout_seconds=settings.llm_timeout_seconds,
                )
        elif provider == "gemini":
            used_model = model or "gemini-2.5-flash"
            raw_json = _call_gemini(
                raw_text=raw_text,
                api_key=api_key,
                model=used_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        else:
            return fallback_rule_based_extract(raw_text)

        # Normalize dates if AI returned non-ISO parseable dates and uppercase currency
        if isinstance(raw_json, dict):
            for date_key in ("invoice_date", "due_date"):
                if raw_json.get(date_key):
                    norm = normalize_date_string(str(raw_json[date_key]))
                    if norm:
                        raw_json[date_key] = norm
            if isinstance(raw_json.get("currency"), str) and raw_json["currency"].strip():
                raw_json["currency"] = raw_json["currency"].strip().upper()

        validated = ExtractedInvoiceSchema.model_validate(raw_json)
        if extra_notes:
            validated.extraction_notes = [*extra_notes, *validated.extraction_notes]
        confidences = _sanitize_confidences(validated.field_confidences)
        validated.field_confidences = confidences
        return ExtractionOutcome(
            extraction_method=method_name,
            ai_provider=provider,
            ai_model=used_model,
            schema_valid=True,
            extracted=validated,
            raw_extracted_json=validated.model_dump(),
            field_confidences=confidences,
            extraction_notes=validated.extraction_notes,
        )
    except (ValidationError, json.JSONDecodeError) as exc:
        logger.warning("AI response failed schema validation (%s): %s", provider, type(exc).__name__)
        empty = ExtractedInvoiceSchema(
            field_confidences={field: None for field in EXTRACTION_FIELDS},
            extraction_notes=[f"AI provider '{provider}' returned output that failed Pydantic schema validation."],
        )
        return ExtractionOutcome(
            extraction_method=method_name,
            ai_provider=provider,
            ai_model=used_model,
            schema_valid=False,
            extracted=empty,
            raw_extracted_json={"error": "schema_validation_failed"},
            field_confidences={field: None for field in EXTRACTION_FIELDS},
            extraction_notes=empty.extraction_notes,
        )
    except Exception as exc:
        logger.warning(
            "AI provider '%s' unavailable (%s); falling back to rule-based extraction.",
            provider,
            type(exc).__name__,
        )
        return fallback_rule_based_extract(
            raw_text,
            unavailable_reason=(
                f"AI provider '{provider}' was unavailable ({type(exc).__name__}); "
                "rule-based fallback extraction was used instead."
            ),
        )
