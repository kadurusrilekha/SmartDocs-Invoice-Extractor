from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.config import Settings, get_settings
from app.database import get_db
from app.models import Invoice
from app.routes.invoices import to_invoice_summary
from app.schemas import DashboardStatsOut, SystemStatusOut
from app.services.ocr_service import is_windows_ocr_available

router = APIRouter(prefix="/api", tags=["Dashboard & System"])


@router.get("/dashboard", response_model=DashboardStatsOut)
def get_dashboard_stats(db: Session = Depends(get_db)) -> DashboardStatsOut:
    """Return live invoice metrics computed directly from SQLite."""
    total_invoices = db.query(Invoice).count()
    successfully_extracted = db.query(Invoice).filter(Invoice.processing_status == "extracted").count()
    pending_human_review = (
        db.query(Invoice)
        .filter(Invoice.review_status.in_(["pending_review", "flagged"]))
        .count()
    )
    possible_duplicates = (
        db.query(Invoice)
        .filter(Invoice.duplicate_status.in_(["possible_duplicate", "exact_duplicate"]))
        .count()
    )
    validation_errors = db.query(Invoice).filter(Invoice.validation_status == "error").count()
    ready_for_approval = db.query(Invoice).filter(Invoice.review_status == "ready_for_approval").count()

    recent = (
        db.query(Invoice)
        .options(joinedload(Invoice.extraction_results))
        .order_by(Invoice.created_at.desc())
        .limit(8)
        .all()
    )

    return DashboardStatsOut(
        total_invoices=total_invoices,
        successfully_extracted=successfully_extracted,
        pending_human_review=pending_human_review,
        possible_duplicates=possible_duplicates,
        validation_errors=validation_errors,
        ready_for_approval=ready_for_approval,
        recent_invoices=[to_invoice_summary(inv) for inv in recent],
    )


@router.get("/system/status", response_model=SystemStatusOut)
def get_system_status(settings: Settings = Depends(get_settings)) -> SystemStatusOut:
    """Report active AI/OCR configuration status without exposing any secret values."""
    provider, api_key, model, _ = settings.resolve_llm_config()
    tess_cmd = settings.resolve_tesseract_cmd()
    return SystemStatusOut(
        app_name=settings.app_name,
        environment=settings.environment,
        ai_configured=bool(provider != "none" and api_key),
        ai_provider=provider,
        ai_model=model,
        tesseract_available=bool(tess_cmd),
        windows_ocr_fallback_available=settings.enable_windows_ocr_fallback and is_windows_ocr_available(),
        validation_rounding_tolerance=settings.validation_rounding_tolerance,
        max_file_size_mb=settings.max_file_size_mb,
    )


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}
