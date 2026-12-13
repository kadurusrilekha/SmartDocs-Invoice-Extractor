from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings, get_settings  # noqa: E402
from app.database import Base, create_app_engine, get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Invoice, InvoiceLineItem  # noqa: E402
from app.services.ai_extractor import (  # noqa: E402
    extract_structured_invoice,
    fallback_rule_based_extract,
)
from app.services.duplicate_service import (  # noqa: E402
    normalize_invoice_number,
    normalize_vendor_name,
)
from app.services.ocr_service import (  # noqa: E402
    check_windows_ocr_availability,
    is_windows_ocr_available,
    reset_windows_ocr_cache,
)
from app.services.validation_service import validate_invoice_record  # noqa: E402


@pytest.fixture()
def test_env(tmp_path: Path):
    db_path = tmp_path / "test_invoices.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        upload_dir=str(upload_dir),
        max_file_size_mb=5,
        validation_rounding_tolerance=0.02,
        llm_provider="none",
        llm_api_key=None,
        openai_api_key=None,
        gemini_api_key=None,
    )

    engine = create_app_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        yield client, settings, TestingSessionLocal


def test_normalization_helpers():
    assert normalize_vendor_name("Thames Valley Civil Works Ltd.") == "thames valley civil works"
    assert normalize_vendor_name("THAMES VALLEY CIVIL WORKS LIMITED") == "thames valley civil works"
    assert normalize_invoice_number("inv-2026/1001 ") == "INV20261001"


def test_fallback_extraction_no_ai_key():
    sample_text = """
    Thames Valley Civil Works Ltd
    Address: 42 Station Road, Oxford
    VAT Reg: GB123456789
    Invoice Number: INV-2026-1001
    Invoice Date: 2026-11-05
    Due Date: 2026-12-05
    PO Number: PO-CC-4410
    Currency: GBP
    Road Resurfacing Asphalt   2   450.00   20%   900.00
    Subtotal: 900.00
    Total Tax: 180.00
    Grand Total: 1080.00
    """
    outcome = fallback_rule_based_extract(sample_text)
    assert outcome.extraction_method == "fallback_rule_based"
    assert outcome.ai_provider is None
    assert outcome.schema_valid is True
    assert outcome.extracted.vendor_name == "Thames Valley Civil Works Ltd"
    assert outcome.extracted.invoice_number == "INV-2026-1001"
    assert outcome.extracted.invoice_date == "2026-11-05"
    assert outcome.extracted.due_date == "2026-12-05"
    assert outcome.extracted.currency == "GBP"
    assert outcome.extracted.grand_total == 1080.0
    assert len(outcome.extracted.line_items) == 1
    # Confidence scores must never be invented in fallback mode
    assert all(v is None for v in outcome.field_confidences.values())


def test_ai_extraction_schema_validation_and_bad_json_handling(tmp_path: Path):
    ai_settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'ai.db').as_posix()}",
        upload_dir=str(tmp_path / "up"),
        llm_provider="openai",
        openai_api_key="test-key-not-real",
    )

    valid_payload = {
        "vendor_name": "Civic IT Systems Ltd",
        "vendor_address": "10 High St",
        "vendor_tax_id": "GB111222333",
        "invoice_number": "INV-900",
        "invoice_date": "12/11/2026",
        "due_date": "2026-12-12",
        "currency": "GBP",
        "po_number": "PO-10",
        "line_items": [
            {"description": "Annual License", "quantity": 1, "unit_price": 500.0, "tax_rate": 20.0, "line_total": 500.0}
        ],
        "subtotal": 500.0,
        "total_tax": 100.0,
        "grand_total": 600.0,
        "field_confidences": {"vendor_name": 0.96, "grand_total": 0.98},
        "extraction_notes": [],
    }
    with patch("app.services.ai_extractor._call_openai_style", return_value=valid_payload):
        res = extract_structured_invoice("Sample invoice text", ai_settings)
    assert res.extraction_method == "llm_openai"
    assert res.schema_valid is True
    assert res.extracted.invoice_date == "2026-11-12"
    assert res.field_confidences["vendor_name"] == 0.96
    assert res.field_confidences["currency"] is None

    # Invalid Pydantic schema from LLM should be flagged, not silently accepted
    bad_payload = {"grand_total": "not-a-number", "line_items": "invalid-type"}
    with patch("app.services.ai_extractor._call_openai_style", return_value=bad_payload):
        res_bad = extract_structured_invoice("Sample invoice text", ai_settings)
    assert res_bad.schema_valid is False
    assert "failed Pydantic schema validation" in res_bad.extraction_notes[0]


def test_groq_primary_config_and_fallback_on_api_unavailable(tmp_path: Path):
    # Empty GROQ_API_KEY must stay in fallback mode
    empty_groq_settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'empty_groq.db').as_posix()}",
        upload_dir=str(tmp_path / "up_empty"),
        llm_provider="auto",
        groq_api_key="",
        openai_api_key=None,
        gemini_api_key=None,
        llm_api_key=None,
    )
    assert empty_groq_settings.resolve_llm_config() == ("none", None, None, None)

    # Configured GROQ_API_KEY resolves Groq as primary provider in auto mode
    groq_settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'groq.db').as_posix()}",
        upload_dir=str(tmp_path / "up_groq"),
        llm_provider="auto",
        groq_api_key="gsk_test_not_real",
        openai_api_key="sk_secondary",
    )
    provider, key, model, base_url = groq_settings.resolve_llm_config()
    assert provider == "groq"
    assert key == "gsk_test_not_real"
    assert model == "openai/gpt-oss-120b"
    assert base_url == "https://api.groq.com/openai/v1"

    sample_text = """
    Thames Valley Civil Works Ltd
    Invoice Number: INV-2026-1001
    Invoice Date: 2026-11-05
    Currency: GBP
    Road Resurfacing Asphalt   2   450.00   20%   900.00
    Subtotal: 900.00
    Total Tax: 180.00
    Grand Total: 1080.00
    """

    # Mocked successful Groq call preserving missing fields as null
    groq_payload = {
        "vendor_name": "Thames Valley Civil Works Ltd",
        "vendor_address": None,
        "vendor_tax_id": None,
        "invoice_number": "INV-2026-1001",
        "invoice_date": "2026-11-05",
        "due_date": None,
        "currency": "GBP",
        "po_number": None,
        "line_items": [
            {"description": "Road Resurfacing Asphalt", "quantity": 2, "unit_price": 450.0, "tax_rate": 20.0, "line_total": 900.0}
        ],
        "subtotal": 900.0,
        "total_tax": 180.0,
        "grand_total": 1080.0,
        "field_confidences": {},
        "extraction_notes": [],
    }
    with patch("app.services.ai_extractor._call_openai_style", return_value=groq_payload) as mock_call:
        res_ok = extract_structured_invoice(sample_text, groq_settings)
    mock_call.assert_called_once()
    call_kwargs = mock_call.call_args.kwargs
    assert call_kwargs["model"] == "openai/gpt-oss-120b"
    assert call_kwargs["base_url"] == "https://api.groq.com/openai/v1"
    assert res_ok.extraction_method == "llm_groq"
    assert res_ok.ai_provider == "groq"
    assert res_ok.extracted.vendor_address is None
    assert all(v is None for v in res_ok.field_confidences.values())

    # If configured model returns NotFoundError, auto-discover an available Groq chat model
    import httpx as _httpx
    from openai import NotFoundError as _NotFoundError

    not_found_exc = _NotFoundError(
        message="model_not_found",
        response=_httpx.Response(404, request=_httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")),
        body={"error": {"code": "model_not_found"}},
    )
    with (
        patch("app.services.ai_extractor._call_openai_style", side_effect=[not_found_exc, groq_payload]) as mock_retry,
        patch("app.services.ai_extractor._discover_available_chat_model", return_value="openai/gpt-oss-20b"),
    ):
        res_recovered = extract_structured_invoice(sample_text, groq_settings)
    assert mock_retry.call_count == 2
    assert res_recovered.extraction_method == "llm_groq"
    assert res_recovered.ai_model == "openai/gpt-oss-20b"
    assert "used 'openai/gpt-oss-20b' instead" in res_recovered.extraction_notes[0]

    # If Groq API is unavailable, cleanly fall back to rule-based extraction without false 'no key' message
    with patch("app.services.ai_extractor._call_openai_style", side_effect=ConnectionError("Groq unreachable")):
        res_fb = extract_structured_invoice(sample_text, groq_settings)
    assert res_fb.extraction_method == "fallback_rule_based"
    assert res_fb.ai_provider is None
    assert res_fb.schema_valid is True
    assert res_fb.extracted.vendor_name == "Thames Valley Civil Works Ltd"
    assert res_fb.extracted.invoice_number == "INV-2026-1001"
    assert res_fb.extracted.grand_total == 1080.0
    assert "unavailable" in res_fb.extraction_notes[0].lower()
    assert not any("no ai llm api key is configured" in n.lower() for n in res_fb.extraction_notes)
    assert all(v is None for v in res_fb.field_confidences.values())


def test_fallback_extraction_inr_and_stacked_totals():
    stacked_inr_text = """
    TAX INVOICE
    Aarav Office Supplies
    12 Market Road
    Hyderabad, Telangana 500001
    Tax ID: 36AABCA1234D1Z5
    Invoice Number: AOS-2026-1042
    Invoice Date: 10-12-2026
    Due Date: 09-01-2027
    Purchase Order: CC-PO-7781
    Description
    Qty
    Unit Price (INR) Tax %
    Line Total (INR)
    Office printer paper (ream)
    10
    250.00
    18.0%
    2,500.00
    Blue ballpoint pens (box)
    5
    120.00
    18.0%
    600.00
    Subtotal
    INR 3,100.00
    Tax
    INR 558.00
    Grand Total
    INR 3,658.00
    """
    outcome = fallback_rule_based_extract(stacked_inr_text)
    assert outcome.extracted.vendor_name == "Aarav Office Supplies"
    assert outcome.extracted.vendor_tax_id == "36AABCA1234D1Z5"
    assert outcome.extracted.invoice_number == "AOS-2026-1042"
    assert outcome.extracted.invoice_date == "2026-12-10"
    assert outcome.extracted.due_date == "2027-01-09"
    assert outcome.extracted.po_number == "CC-PO-7781"
    assert outcome.extracted.currency == "INR"
    assert outcome.extracted.subtotal == 3100.0
    assert outcome.extracted.total_tax == 558.0
    assert outcome.extracted.grand_total == 3658.0
    assert len(outcome.extracted.line_items) == 2
    assert outcome.extracted.line_items[0].line_total == 2500.0
    assert outcome.extracted.line_items[1].line_total == 600.0


def test_groq_pipeline_still_runs_validation_duplicates_and_human_review(tmp_path: Path):
    db_path = tmp_path / "groq_e2e.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    groq_settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{db_path.as_posix()}",
        upload_dir=str(upload_dir),
        llm_provider="groq",
        groq_api_key="gsk_test_not_real",
    )
    engine = create_app_engine(groq_settings.database_url)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()
    app.dependency_overrides[get_db] = lambda: (yield from _session_gen(TestingSessionLocal))
    app.dependency_overrides[get_settings] = lambda: groq_settings

    groq_payload = {
        "vendor_name": "Thames Valley Civil Works Ltd",
        "vendor_address": "42 Station Road, Oxford, OX1 2JD",
        "vendor_tax_id": "GB123456789",
        "invoice_number": "INV-2026-1001",
        "invoice_date": "2026-11-05",
        "due_date": "2026-12-05",
        "currency": "GBP",
        "po_number": "PO-CC-4410",
        "line_items": [
            {"description": "Road Resurfacing Asphalt", "quantity": 2, "unit_price": 450.0, "tax_rate": 20.0, "line_total": 900.0},
            {"description": "Traffic Cone Hire", "quantity": 10, "unit_price": 35.0, "tax_rate": 20.0, "line_total": 350.0},
        ],
        "subtotal": 1250.0,
        "total_tax": 250.0,
        "grand_total": 1500.0,
        "field_confidences": {},
        "extraction_notes": [],
    }

    sample_pdf = PROJECT_ROOT / "sample_invoices" / "01_normal_invoice.pdf"
    with TestClient(app) as client, patch("app.services.ai_extractor._call_openai_style", return_value=groq_payload):
        with sample_pdf.open("rb") as fh1:
            r1 = client.post("/api/invoices/upload?auto_process=true", files={"file": ("inv1.pdf", fh1, "application/pdf")})
        with sample_pdf.open("rb") as fh2:
            r2 = client.post("/api/invoices/upload?auto_process=true", files={"file": ("inv2.pdf", fh2, "application/pdf")})

    assert r1.status_code == 201 and r2.status_code == 201
    d1, d2 = r1.json(), r2.json()
    assert d1["latest_extraction"]["extraction_method"] == "llm_groq"
    assert d1["validation_status"] == "valid"
    assert d1["needs_human_review"] is True
    assert d2["duplicate_status"] == "exact_duplicate"
    assert d2["review_status"] == "flagged"
    assert d2["needs_human_review"] is True


def _session_gen(session_factory):
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def test_validation_calculations_and_tolerance():
    inv = Invoice(
        id=1,
        original_filename="calc.pdf",
        stored_filename="calc.pdf",
        storage_path="/tmp/calc.pdf",
        mime_type="application/pdf",
        file_size=100,
        file_sha256="a" * 64,
        vendor_name="Test Supplier",
        invoice_number="INV-1",
        invoice_date="2026-11-10",
        due_date="2026-11-01",  # earlier than invoice date -> error
        currency="GBP",
        subtotal=100.00,
        total_tax=20.00,
        grand_total=125.00,  # mismatch -> error
    )
    inv.line_items = [
        InvoiceLineItem(line_index=0, description="Item A", quantity=2, unit_price=40.00, tax_rate=20.0, line_total=90.00)
    ]

    result = validate_invoice_record(inv, latest_extraction=None, tolerance=0.02)
    assert result["overall_status"] == "error"
    checks_by_id = {c["rule_id"]: c for c in result["checks"]}
    assert checks_by_id["date_logic"]["status"] == "error"
    assert checks_by_id["line_item_arithmetic"]["status"] == "error"
    assert checks_by_id["subtotal_check"]["status"] == "error"
    assert checks_by_id["grand_total_check"]["status"] == "error"

    # Now fix values within rounding tolerance (0.01 difference allowed under 0.02)
    inv.due_date = "2026-12-10"
    inv.line_items[0].line_total = 80.01
    inv.subtotal = 80.00
    inv.total_tax = 16.00
    inv.grand_total = 96.01
    res_tol = validate_invoice_record(inv, latest_extraction=None, tolerance=0.02)
    checks_tol = {c["rule_id"]: c for c in res_tol["checks"]}
    assert checks_tol["line_item_arithmetic"]["status"] == "pass"
    assert checks_tol["subtotal_check"]["status"] == "pass"
    assert checks_tol["grand_total_check"]["status"] == "pass"


def test_file_upload_security_rejections(test_env):
    client, _, _ = test_env

    # Reject disallowed extension
    res_ext = client.post(
        "/api/invoices/upload",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert res_ext.status_code == 400
    assert "Unsupported file type" in res_ext.json()["detail"]

    # Reject spoofed PDF (wrong magic bytes)
    res_fake_pdf = client.post(
        "/api/invoices/upload",
        files={"file": ("fake.pdf", b"NOT_A_PDF_HEADER", "application/pdf")},
    )
    assert res_fake_pdf.status_code == 400
    assert "Invalid PDF file" in res_fake_pdf.json()["detail"]

    # Reject oversized file (> 5 MB in test settings)
    big_bytes = b"%PDF-1.4\n" + (b"0" * (6 * 1024 * 1024))
    res_big = client.post(
        "/api/invoices/upload",
        files={"file": ("huge.pdf", big_bytes, "application/pdf")},
    )
    assert res_big.status_code == 413


def test_end_to_end_synthetic_invoices_and_human_review(test_env):
    client, _, _ = test_env
    sample_dir = PROJECT_ROOT / "sample_invoices"
    assert sample_dir.is_dir(), "Run scripts/generate_test_invoices.py first"

    def upload(name: str):
        path = sample_dir / name
        with path.open("rb") as fh:
            resp = client.post("/api/invoices/upload?auto_process=true", files={"file": (name, fh, "application/octet-stream")})
        assert resp.status_code == 201, resp.text
        return resp.json()

    # 1. Normal invoice
    inv1 = upload("01_normal_invoice.pdf")
    assert inv1["processing_status"] == "extracted"
    assert inv1["vendor_name"] == "Thames Valley Civil Works Ltd"
    assert inv1["invoice_number"] == "INV-2026-1001"
    assert inv1["grand_total"] == 1500.0
    assert inv1["validation_status"] == "valid"
    assert inv1["duplicate_status"] == "none"
    assert inv1["needs_human_review"] is True  # Never auto-approved for payment
    assert inv1["latest_extraction"]["extraction_method"] == "fallback_rule_based"

    # Safe preview PNG endpoint works
    prev = client.get(f"/api/invoices/{inv1['id']}/preview?page=1")
    assert prev.status_code == 200
    assert prev.headers["content-type"] == "image/png"
    assert prev.headers["x-content-type-options"] == "nosniff"

    # 2. Scanned/blurry PNG invoice (OCR)
    inv2 = upload("02_scanned_blurry_invoice.png")
    assert inv2["processing_status"] == "extracted"
    assert inv2["latest_extraction"]["ocr_used"] is True
    assert inv2["needs_human_review"] is True

    # 3. Missing fields invoice
    inv3 = upload("03_missing_fields_invoice.pdf")
    assert inv3["processing_status"] == "extracted"
    assert inv3["invoice_number"] is None
    assert inv3["validation_status"] == "error"
    req_chk = next(c for c in inv3["latest_validation"]["checks"] if c["rule_id"] == "required_fields")
    assert req_chk["status"] == "error"
    assert "invoice_number" in req_chk["message"]

    # 4. Incorrect totals invoice
    inv4 = upload("04_incorrect_totals_invoice.pdf")
    assert inv4["processing_status"] == "extracted"
    assert inv4["validation_status"] == "error"
    val_map = {c["rule_id"]: c for c in inv4["latest_validation"]["checks"]}
    assert val_map["line_item_arithmetic"]["status"] == "error"
    assert val_map["grand_total_check"]["status"] == "error"

    # 5. Exact duplicate invoice (Thames Valley Civil Works Limited + INV-2026-1001)
    inv5 = upload("05_duplicate_invoice.pdf")
    assert inv5["duplicate_status"] == "exact_duplicate"
    assert inv5["review_status"] == "flagged"
    assert len(inv5["duplicate_matches"]) >= 1
    assert inv5["duplicate_matches"][0]["matched_invoice_id"] == inv1["id"]

    # 6. Possible duplicate invoice (missing invoice number, same vendor + date + total)
    inv6 = upload("06_possible_duplicate_missing_invno.pdf")
    assert inv6["duplicate_status"] == "possible_duplicate"
    assert any(m["matched_invoice_id"] == inv1["id"] for m in inv6["duplicate_matches"])

    # Human correction + review workflow on inv3
    patch_res = client.patch(
        f"/api/invoices/{inv3['id']}",
        json={
            "invoice_number": "INV-2026-MID-01",
            "due_date": "2026-12-18",
            "subtotal": 420.0,
            "total_tax": 0.0,
            "reviewer_name": "Jane Doe",
            "notes": "Entered missing invoice number from supplier email.",
        },
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["is_human_corrected"] is True
    assert patched["invoice_number"] == "INV-2026-MID-01"
    # Original extracted JSON stays intact
    assert patched["latest_extraction"]["raw_extracted_json"]["invoice_number"] is None

    # Mark ready for approval
    rev_res = client.post(
        f"/api/invoices/{inv3['id']}/review",
        json={
            "action": "mark_ready_for_approval",
            "reviewer_name": "Jane Doe",
            "notes": "Verified against council PO log.",
        },
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["review_status"] == "ready_for_approval"

    # Dashboard stats reflect real SQLite rows
    dash = client.get("/api/dashboard").json()
    assert dash["total_invoices"] == 6
    assert dash["successfully_extracted"] == 6
    assert dash["possible_duplicates"] >= 2
    assert dash["validation_errors"] >= 1
    assert dash["ready_for_approval"] == 1

    # Comma-separated filters match dashboard card counts
    dup_filtered = client.get("/api/invoices?duplicate_status=exact_duplicate,possible_duplicate").json()
    assert len(dup_filtered) == dash["possible_duplicates"]
    rev_filtered = client.get("/api/invoices?review_status=pending_review,flagged").json()
    assert len(rev_filtered) == dash["pending_human_review"]


def _build_scanned_pdf(tmp_path: Path, filename: str = "scanned_style.pdf") -> Path:
    import pymupdf
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (1200, 800), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((60, 60), "Vendor: Alpine Utilities Corp", fill=(0, 0, 0))
    draw.text((60, 110), "Invoice Number: ALP-9001", fill=(0, 0, 0))
    draw.text((60, 160), "Invoice Date: 2026-12-01", fill=(0, 0, 0))
    draw.text((60, 210), "Currency: USD", fill=(0, 0, 0))
    draw.text((60, 260), "Grand Total: 250.00", fill=(0, 0, 0))
    img_path = tmp_path / "scan_page.png"
    img.save(img_path, format="PNG")

    pdf_path = tmp_path / filename
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(20, 20, 575, 420), filename=str(img_path))
    doc.save(pdf_path)
    doc.close()
    return pdf_path


def test_scanned_pdf_triggers_ocr(test_env, tmp_path: Path):
    client, _, _ = test_env
    pdf_path = _build_scanned_pdf(tmp_path)

    with pdf_path.open("rb") as fh:
        res = client.post("/api/invoices/upload?auto_process=true", files={"file": ("scanned_style.pdf", fh, "application/pdf")})
    assert res.status_code == 201
    data = res.json()
    assert data["latest_extraction"]["document_type"] == "scanned_pdf"
    assert data["latest_extraction"]["ocr_used"] is True
    assert data["needs_human_review"] is True


def test_windows_ocr_availability_caching_and_timeout_diagnostics(caplog):
    reset_windows_ocr_cache()
    try:
        with (
            patch("app.services.ocr_service.os.name", "nt"),
            patch("app.services.ocr_service._resolve_powershell_exe", return_value="powershell.exe"),
            patch(
                "app.services.ocr_service.subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="powershell.exe", timeout=25),
            ) as mock_run,
        ):
            with caplog.at_level("WARNING"):
                avail, reason = check_windows_ocr_availability()
                # Second call inside failure TTL must reuse cache without spawning PowerShell again
                avail_cached = is_windows_ocr_available()

        assert avail is False
        assert avail_cached is False
        assert reason is not None and "timed out" in reason.lower()
        assert mock_run.call_count == 1
        assert "timed out" in caplog.text.lower()

        reset_windows_ocr_cache()
        ok_proc = MagicMock(returncode=0, stdout="true\r\n", stderr="")
        with (
            patch("app.services.ocr_service.os.name", "nt"),
            patch("app.services.ocr_service._resolve_powershell_exe", return_value="powershell.exe"),
            patch("app.services.ocr_service.subprocess.run", return_value=ok_proc) as mock_run_ok,
        ):
            assert is_windows_ocr_available() is True
            assert is_windows_ocr_available() is True
        assert mock_run_ok.call_count == 1
    finally:
        reset_windows_ocr_cache()


def _create_isolated_groq_client(tmp_path: Path, name: str):
    db_path = tmp_path / f"{name}.db"
    upload_dir = tmp_path / f"uploads_{name}"
    upload_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{db_path.as_posix()}",
        upload_dir=str(upload_dir),
        tesseract_cmd=None,
        enable_windows_ocr_fallback=True,
        llm_provider="groq",
        groq_api_key="gsk_test_not_real",
    )
    engine = create_app_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()
    app.dependency_overrides[get_db] = lambda: (yield from _session_gen(session_factory))
    app.dependency_overrides[get_settings] = lambda: settings
    return app, settings


def test_windows_ocr_error_propagation_to_invoice_and_history(tmp_path: Path, caplog):
    pdf_path = _build_scanned_pdf(tmp_path, "scanned_err.pdf")
    app_timeout, _ = _create_isolated_groq_client(tmp_path, "ocr_timeout")

    reset_windows_ocr_cache()
    try:
        with (
            TestClient(app_timeout) as client,
            patch("app.services.ocr_service.os.name", "nt"),
            patch("app.services.ocr_service._resolve_powershell_exe", return_value="powershell.exe"),
            patch("app.config.Settings.resolve_tesseract_cmd", return_value=None),
            patch(
                "app.services.ocr_service.subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="powershell.exe", timeout=45),
            ),
            patch("app.services.ai_extractor._call_openai_style") as mock_groq,
            caplog.at_level("WARNING"),
        ):
            with pdf_path.open("rb") as fh:
                res = client.post(
                    "/api/invoices/upload?auto_process=true",
                    files={"file": ("scanned_err.pdf", fh, "application/pdf")},
                )

        assert res.status_code == 201
        mock_groq.assert_not_called()
        data = res.json()
        assert data["processing_status"] == "failed"
        assert data["latest_extraction"]["text_extraction_method"] == "windows_ocr_fallback"
        assert any("timed out" in w.lower() for w in data["latest_extraction"]["ocr_warnings"])
        assert "timed out" in (data["error_message"] or "").lower()
        assert any("ocr failure detail:" in r.lower() and "timed out" in r.lower() for r in data["review_reasons"])
        assert "timed out" in (data["review_history"][0]["notes"] or "").lower()
        assert "timed out" in caplog.text.lower()

        # Non-zero engine-missing exit code must surface the real WinRT engine failure reason
        reset_windows_ocr_cache()
        app_no_engine, _ = _create_isolated_groq_client(tmp_path, "ocr_no_engine")
        no_engine_proc = MagicMock(
            returncode=2,
            stdout="",
            stderr="WINDOWS_OCR_NO_ENGINE: TryCreateFromUserProfileLanguages() returned null.",
        )
        with (
            TestClient(app_no_engine) as client2,
            patch("app.services.ocr_service.os.name", "nt"),
            patch("app.services.ocr_service._resolve_powershell_exe", return_value="powershell.exe"),
            patch("app.config.Settings.resolve_tesseract_cmd", return_value=None),
            patch("app.services.ocr_service.subprocess.run", return_value=no_engine_proc),
        ):
            with pdf_path.open("rb") as fh:
                res2 = client2.post(
                    "/api/invoices/upload?auto_process=true",
                    files={"file": ("scanned_err.pdf", fh, "application/pdf")},
                )

        assert res2.status_code == 201
        data2 = res2.json()
        assert data2["processing_status"] == "failed"
        assert data2["latest_extraction"]["text_extraction_method"] == "unavailable"
        assert any("user profile languages" in w.lower() for w in data2["latest_extraction"]["ocr_warnings"])
        assert "user profile languages" in (data2["error_message"] or "").lower()
        assert "user profile languages" in (data2["review_history"][0]["notes"] or "").lower()
    finally:
        reset_windows_ocr_cache()


def test_windows_ocr_success_passes_text_to_groq_without_double_probe(tmp_path: Path):
    pdf_path = _build_scanned_pdf(tmp_path, "scanned_ok.pdf")
    app, _ = _create_isolated_groq_client(tmp_path, "ocr_ok")

    ocr_text = (
        "TAX INVOICE\n"
        "Alpine Utilities Corp\n"
        "Invoice Number: ALP-9001\n"
        "Invoice Date: 2026-12-01\n"
        "Currency: USD\n"
        "Grand Total: 250.00"
    )
    ok_proc = MagicMock(returncode=0, stdout=ocr_text, stderr="")
    groq_payload = {
        "vendor_name": "Alpine Utilities Corp",
        "vendor_address": None,
        "vendor_tax_id": None,
        "invoice_number": "ALP-9001",
        "invoice_date": "2026-12-01",
        "due_date": None,
        "currency": "USD",
        "po_number": None,
        "line_items": [],
        "subtotal": 250.0,
        "total_tax": 0.0,
        "grand_total": 250.0,
        "field_confidences": {},
        "extraction_notes": [],
    }

    reset_windows_ocr_cache()
    try:
        with (
            TestClient(app) as client,
            patch("app.services.ocr_service.os.name", "nt"),
            patch("app.services.ocr_service._resolve_powershell_exe", return_value="powershell.exe"),
            patch("app.config.Settings.resolve_tesseract_cmd", return_value=None),
            patch("app.services.ocr_service.subprocess.run", return_value=ok_proc) as mock_ps,
            patch("app.services.ai_extractor._call_openai_style", return_value=groq_payload) as mock_groq,
        ):
            with pdf_path.open("rb") as fh:
                res = client.post(
                    "/api/invoices/upload?auto_process=true",
                    files={"file": ("scanned_ok.pdf", fh, "application/pdf")},
                )

        assert res.status_code == 201
        # Only a single PowerShell OCR invocation (no separate pre-probe subprocess)
        assert mock_ps.call_count == 1
        mock_groq.assert_called_once()
        assert "ALP-9001" in mock_groq.call_args.kwargs["raw_text"]

        data = res.json()
        assert data["processing_status"] == "extracted"
        assert data["vendor_name"] == "Alpine Utilities Corp"
        assert data["invoice_number"] == "ALP-9001"
        assert data["grand_total"] == 250.0
        assert data["latest_extraction"]["text_extraction_method"] == "windows_ocr_fallback"
        assert data["latest_extraction"]["extraction_method"] == "llm_groq"
        assert data["latest_extraction"]["ai_provider"] == "groq"
    finally:
        reset_windows_ocr_cache()
