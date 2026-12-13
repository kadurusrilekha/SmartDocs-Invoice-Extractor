from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Invoice(Base):
    """Master invoice record storing file metadata, current extracted/corrected fields, and workflow status."""

    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Processing & workflow status
    processing_status: Mapped[str] = mapped_column(String(40), nullable=False, default="uploaded", index=True)
    review_status: Mapped[str] = mapped_column(String(40), nullable=False, default="pending_review", index=True)
    needs_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    review_reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    # Current active invoice fields (initially populated from extraction, updated by human corrections)
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    normalized_vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    vendor_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    vendor_tax_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    invoice_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    normalized_invoice_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    invoice_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    due_date: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    subtotal: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_tax: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    grand_total: Mapped[Optional[float]] = mapped_column(Float, nullable=True, index=True)

    is_human_corrected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    duplicate_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unchecked", index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    line_items: Mapped[list["InvoiceLineItem"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineItem.line_index",
    )
    extraction_results: Mapped[list["ExtractionResult"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ExtractionResult.created_at.desc()",
    )
    validation_results: Mapped[list["ValidationResult"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="ValidationResult.created_at.desc()",
    )
    duplicate_matches: Mapped[list["DuplicateMatch"]] = relationship(
        back_populates="invoice",
        foreign_keys="DuplicateMatch.invoice_id",
        cascade="all, delete-orphan",
        order_by="DuplicateMatch.created_at.desc()",
    )
    matched_by_duplicates: Mapped[list["DuplicateMatch"]] = relationship(
        back_populates="matched_invoice",
        foreign_keys="DuplicateMatch.matched_invoice_id",
        cascade="all, delete-orphan",
    )
    review_history: Mapped[list["HumanReviewHistory"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="HumanReviewHistory.created_at.desc()",
    )


class InvoiceLineItem(Base):
    """Line item belonging to an invoice."""

    __tablename__ = "invoice_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    quantity: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tax_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    line_total: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="extracted")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    invoice: Mapped["Invoice"] = relationship(back_populates="line_items")


class ExtractionResult(Base):
    """Immutable snapshot of OCR/PDF text extraction and AI/fallback structured extraction."""

    __tablename__ = "extraction_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    text_extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ocr_quality_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ocr_warnings: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    raw_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    extraction_method: Mapped[str] = mapped_column(String(64), nullable=False)
    ai_provider: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ai_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    raw_extracted_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    field_confidences: Mapped[dict[str, Optional[float]]] = mapped_column(JSON, nullable=False, default=dict)
    schema_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    extraction_notes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    invoice: Mapped["Invoice"] = relationship(back_populates="extraction_results")


class ValidationResult(Base):
    """Validation check run results for an invoice."""

    __tablename__ = "validation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    overall_status: Mapped[str] = mapped_column(String(32), nullable=False)
    tolerance_used: Mapped[float] = mapped_column(Float, nullable=False, default=0.02)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    invoice: Mapped["Invoice"] = relationship(back_populates="validation_results")


class DuplicateMatch(Base):
    """Detected exact or possible duplicate relationship between two invoices."""

    __tablename__ = "duplicate_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    matched_invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    match_type: Mapped[str] = mapped_column(String(32), nullable=False)
    match_reason: Mapped[str] = mapped_column(Text, nullable=False)
    matched_fields: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    confidence_note: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    invoice: Mapped["Invoice"] = relationship(back_populates="duplicate_matches", foreign_keys=[invoice_id])
    matched_invoice: Mapped["Invoice"] = relationship(
        back_populates="matched_by_duplicates", foreign_keys=[matched_invoice_id]
    )


class HumanReviewHistory(Base):
    """Audit log of human corrections and review decisions."""

    __tablename__ = "human_review_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewer_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Accounts Clerk")
    previous_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    new_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    changes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    invoice: Mapped["Invoice"] = relationship(back_populates="review_history")
