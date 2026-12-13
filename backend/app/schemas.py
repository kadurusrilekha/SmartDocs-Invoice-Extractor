from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ExtractedLineItemSchema(BaseModel):
    """Structured schema for a single extracted invoice line item."""

    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    tax_rate: Optional[float] = None
    line_total: Optional[float] = None


class ExtractedInvoiceSchema(BaseModel):
    """Strict Pydantic schema used to validate AI or fallback structured invoice extraction."""

    vendor_name: Optional[str] = None
    vendor_address: Optional[str] = None
    vendor_tax_id: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    currency: Optional[str] = None
    po_number: Optional[str] = None
    line_items: list[ExtractedLineItemSchema] = Field(default_factory=list)
    subtotal: Optional[float] = None
    total_tax: Optional[float] = None
    grand_total: Optional[float] = None
    field_confidences: dict[str, Optional[float]] = Field(default_factory=dict)
    extraction_notes: list[str] = Field(default_factory=list)


class LineItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    line_index: int
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    tax_rate: Optional[float] = None
    line_total: Optional[float] = None
    source: str


class LineItemUpdate(BaseModel):
    description: Optional[str] = None
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    tax_rate: Optional[float] = None
    line_total: Optional[float] = None


class InvoiceFieldsUpdate(BaseModel):
    vendor_name: Optional[str] = None
    vendor_address: Optional[str] = None
    vendor_tax_id: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    currency: Optional[str] = None
    po_number: Optional[str] = None
    subtotal: Optional[float] = None
    total_tax: Optional[float] = None
    grand_total: Optional[float] = None
    line_items: Optional[list[LineItemUpdate]] = None
    reviewer_name: str = Field(default="Accounts Clerk", min_length=1, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=2000)


class ReviewStatusUpdate(BaseModel):
    action: Literal["mark_reviewed", "mark_ready_for_approval", "flag_for_review"]
    reviewer_name: str = Field(default="Accounts Clerk", min_length=1, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=2000)


class ExtractionResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_type: str
    text_extraction_method: str
    ocr_used: bool
    ocr_quality_score: Optional[float] = None
    ocr_warnings: list[str]
    raw_text: Optional[str] = None
    extraction_method: str
    ai_provider: Optional[str] = None
    ai_model: Optional[str] = None
    raw_extracted_json: dict[str, Any]
    field_confidences: dict[str, Optional[float]]
    schema_valid: bool
    extraction_notes: list[str]
    created_at: datetime


class ValidationCheckOut(BaseModel):
    rule_id: str
    name: str
    status: Literal["pass", "warning", "error"]
    message: str
    details: Optional[dict[str, Any]] = None


class ValidationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    overall_status: str
    tolerance_used: float
    checks: list[ValidationCheckOut]
    error_count: int
    warning_count: int
    created_at: datetime


class MatchedInvoiceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    currency: Optional[str] = None
    grand_total: Optional[float] = None
    review_status: str
    created_at: datetime


class DuplicateMatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    matched_invoice_id: int
    match_type: str
    match_reason: str
    matched_fields: list[str]
    confidence_note: str
    created_at: datetime
    matched_invoice: Optional[MatchedInvoiceSummary] = None


class ReviewHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    reviewer_name: str
    previous_status: Optional[str] = None
    new_status: Optional[str] = None
    notes: Optional[str] = None
    changes: list[dict[str, Any]]
    created_at: datetime


class InvoiceSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    original_filename: str
    mime_type: str
    file_size: int
    page_count: int
    processing_status: str
    review_status: str
    needs_human_review: bool
    review_reasons: list[str]
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    currency: Optional[str] = None
    po_number: Optional[str] = None
    grand_total: Optional[float] = None
    is_human_corrected: bool
    validation_status: str
    duplicate_status: str
    error_message: Optional[str] = None
    extraction_method: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class InvoiceDetailOut(InvoiceSummaryOut):
    vendor_address: Optional[str] = None
    vendor_tax_id: Optional[str] = None
    subtotal: Optional[float] = None
    total_tax: Optional[float] = None
    file_sha256: str
    line_items: list[LineItemOut] = Field(default_factory=list)
    latest_extraction: Optional[ExtractionResultOut] = None
    latest_validation: Optional[ValidationResultOut] = None
    duplicate_matches: list[DuplicateMatchOut] = Field(default_factory=list)
    review_history: list[ReviewHistoryOut] = Field(default_factory=list)


class DashboardStatsOut(BaseModel):
    total_invoices: int
    successfully_extracted: int
    pending_human_review: int
    possible_duplicates: int
    validation_errors: int
    ready_for_approval: int
    recent_invoices: list[InvoiceSummaryOut]


class SystemStatusOut(BaseModel):
    app_name: str
    environment: str
    ai_configured: bool
    ai_provider: str
    ai_model: Optional[str] = None
    tesseract_available: bool
    windows_ocr_fallback_available: bool
    validation_rounding_tolerance: float
    max_file_size_mb: int
