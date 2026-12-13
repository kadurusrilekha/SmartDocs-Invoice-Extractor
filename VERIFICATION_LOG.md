# Verification Log

This log records what I actually observed in the workspace—including the automated `pytest` suite, the latest frontend production build, the current records in `backend/storage/invoices.db`, and how earlier test runs compare to what is saved in the database right now.

## Environment During Verification

- **Dates Checked**: `2026-12-12` (initial live DB uploads & fixes) and `2026-12-13` (Invoice #5 test, latest `pytest` run, and latest frontend build)
- **OS**: Windows (Python `3.14.2`, Node.js `v24.13.0`)
- **LLM Configuration**: `LLM_PROVIDER=auto` with `GROQ_API_KEY` set in `backend/.env`, resolving to `groq` (`https://api.groq.com/openai/v1`, model `openai/gpt-oss-120b`)
- **OCR Configuration**: Tesseract binary is not installed on this Windows machine (`tesseract_available: false`); Windows Media OCR fallback is active (`windows_ocr_fallback_available: true`)
- **Validation Rounding Tolerance**: `0.02`

## Root Cause Investigated & Fixed (Groq `NotFoundError`)

1. Checked `backend/.env` and `Settings.resolve_llm_config()` — `.env` loaded properly (`LLM_PROVIDER=auto`, `GROQ_API_KEY` present, `base_url=https://api.groq.com/openai/v1`).
2. Before the fix, `llama-3.3-70b-versatile` returned HTTP `404 NotFoundError` (`model_not_found`) on my Groq key. This actually happened on the very first upload of Invoice #1 (`2026-12-12 16:17:04 UTC`), which fell back to `fallback_rule_based` and recorded `AI provider 'groq' was unavailable (NotFoundError)` in `extraction_results`.
3. **Fixes Applied**:
   - Changed the default Groq model in `backend/app/config.py` to `openai/gpt-oss-120b`.
   - Added automatic `/models` lookup and retry on `NotFoundError` for OpenAI-compatible providers (`groq`, `openai`, `openai_compatible`) in `backend/app/services/ai_extractor.py`.
   - Updated `fallback_rule_based_extract` and `validation_service.py` to handle `INR` (`₹`), stacked currency-prefixed totals (`INR 3,100.00`), comma-formatted amounts, and multiple ISO-4217 currencies dynamically.
   - Reprocessed Invoice #1 (`2026-12-12 16:33:37 UTC`), which then succeeded using `llm_groq` (`openai/gpt-oss-120b`).

---

## Automated Test Suite & Frontend Build Results (Run on `2026-12-13`)

| Check | Command | Observed Result | Scope & Notes |
| --- | --- | --- | --- |
| Backend `pytest` suite | `.\backend\.venv\Scripts\python.exe -m pytest -v backend\tests\test_invoice_system.py` | **10 passed** in `13.59s` | Runs against temporary SQLite DBs (`tmp_path`). AI calls are either disabled (`llm_provider="none"`) or mocked (`_call_openai_style`, `_discover_available_chat_model`). Real `PyMuPDF` and `windows_ocr_fallback` run in the PDF/image tests. |
| Frontend TypeScript + Vite build | `npm --prefix frontend run build` | **Passed** (`tsc -b && vite build`, `1592 modules transformed`, built in `10.73s`) | Produced `dist/index.html` (`0.48 kB`), `dist/assets/index-DEWfqgII.css` (`20.15 kB`), and `dist/assets/index-HCRt3mz8.js` (`254.15 kB`). |

*(Note: An earlier log entry listed `dist/assets/index-DKZanOVR.js 242.88 kB in 19.76s` from an older build; the current build artifacts in `frontend/dist/assets/` are `index-HCRt3mz8.js` and `index-DEWfqgII.css`.)*

---

## Current SQLite Database State (`backend/storage/invoices.db`)

Right now, `backend/storage/invoices.db` contains **5 invoices (IDs 1–5)**—IDs 1–4 created on `2026-12-12` and ID 5 added on `2026-12-13`. The old dashboard count of `8` from an earlier log is **not** the current database count.

### Current Dashboard Metrics Computed from `backend/storage/invoices.db`

- `total_invoices`: **5**
- `successfully_extracted`: **5**
- `pending_human_review` (`pending_review` or `flagged`): **3** (IDs 3, 4, 5)
- `possible_duplicates` (`possible_duplicate` or `exact_duplicate`): **1** (ID 3)
- `validation_errors`: **1** (ID 4; ID 5 initially had 3 errors before human corrections made it `valid`)
- `ready_for_approval`: **1** (ID 1)
- *(Invoice #2 has `review_status: "reviewed"`, so it is neither pending review nor ready for approval.)*

### Recorded Invoices in `backend/storage/invoices.db`

1. **Invoice #1 (`01_clear_standard_invoice.pdf` — Standard Digital PDF, `INR`)**
   - **Extraction history**: First processed (`2026-12-12 16:17:04 UTC`) via `pymupdf_text` + `fallback_rule_based` after Groq `NotFoundError` (3 validation errors). Reprocessed (`16:33:37 UTC`) via `pymupdf_text` + `llm_groq` (`openai/gpt-oss-120b`).
   - **Extracted values**: `Aarav Office Supplies`, Tax ID `36AABCA1234D1Z5`, invoice `AOS-2026-1042`, invoice date `2026-12-10`, due date `2027-01-09`, PO `CC-PO-7781`, `INR`, 2 line items (`2500.00` + `600.00`), subtotal `3100.00`, total tax `558.00`, grand total `3658.00`.
   - **Validation & duplicates**: `validation_status: "valid"` (0 errors, 0 warnings), `duplicate_status: "none"`.
   - **Review history**: Marked `reviewed` (`17:23:41 UTC`) and `ready_for_approval` (`17:23:43 UTC`) by `Accounts Clerk` (`is_human_corrected: false`, `needs_human_review: false`).

2. **Invoice #2 (`02_scanned_style_invoice.pdf` — Image-Only Scanned PDF, `INR`)**
   - **Extraction history**: Processed (`2026-12-12 16:41:16 UTC`) via `windows_ocr_fallback` (`document_type: "scanned_pdf"`, `ocr_used: true`, `ocr_quality_score: null`) + `llm_groq` (`openai/gpt-oss-120b`).
   - **Extracted values**: `BluePeak Facility Services`, GSTIN `36AABCB5678EIZ2`, invoice `BPFS/26/889`, invoice date `2026-12-11`, due date `2027-01-10`, PO `CC-PO-7810`, `INR`, 2 line items (`3400.00` + `1200.00`), subtotal `4600.00`, total tax `828.00`, grand total `5428.00`.
   - **Validation & duplicates**: `validation_status: "warning"` (1 warning for Windows Media OCR fallback), `duplicate_status: "none"`.
   - **Review history**: Marked `reviewed` (`16:48:55 UTC`) by `Accounts Clerk` with a note confirming all details against the original scan and acknowledging the Windows OCR warning (`is_human_corrected: false`, `needs_human_review: false`).

3. **Invoice #3 (`02_scanned_style_invoice.pdf` — Exact Duplicate of Invoice #2)**
   - **Extraction history**: Uploaded and processed (`2026-12-12 17:11:00 UTC`) via `windows_ocr_fallback` + `llm_groq` (`openai/gpt-oss-120b`).
   - **Validation & duplicates**: `validation_status: "warning"` (Windows OCR fallback notice) and `duplicate_status: "exact_duplicate"` matching Invoice #2 on `normalized_vendor_name` (`bluepeak facility`), `invoice_number` (`BPFS/26/889`), `invoice_date`, `grand_total`, and `file_sha256`.
   - **Review history**: Automatically set to `review_status: "flagged"` (`needs_human_review: true`).

4. **Invoice #4 (`03_missing_fields_invoice.pdf` — Missing Required & Optional Fields, `INR`)**
   - **Extraction history**: Processed (`2026-12-12 17:20:30 UTC`) via `pymupdf_text` + `llm_groq` (`openai/gpt-oss-120b`).
   - **Extracted values**: `Metro Tech Distributors` (`44 Station Road, Warangal, Telangana 506002`), `invoice_date: "2026-12-08"`, `currency: "INR"`, 1 line item (`Network cables`, `3 x 400.00`, `18.0%`, `1200.00`), subtotal `1200.00`, total tax `216.00`, grand total `1416.00`. `invoice_number`, `vendor_tax_id`, `due_date`, and `po_number` remained `null` (matching the PDF text `"NOT PROVIDED"` / `"Not stated"`).
   - **Validation & duplicates**: `validation_status: "error"` (1 error: `Missing required invoice field(s): invoice_number.`; 1 warning: missing optional fields `vendor_tax_id, due_date, po_number`), `duplicate_status: "none"`.
   - **Review history**: **Not patched** (`is_human_corrected: false`, no `save_corrections` entries). At `17:22:47 UTC`, `Accounts Clerk` flagged it (`flag_for_review`, `review_status: "flagged"`, `needs_human_review: true`) with the note that the missing fields are absent from the original document and calculations are correct.

5. **Invoice #5 (`04_incorrect_totals_invoice.pdf` — Incorrect Totals + Human Correction, `INR`)**
   - **Extraction history**: Uploaded and processed (`2026-12-13 06:42:20 UTC`) via `pymupdf_text` + `llm_groq` (`openai/gpt-oss-120b`).
   - **Extracted values**: `ClearFlow Equipment Co.`, Tax ID `36AACCC9012F1Z8`, invoice `CFE-INV-332`, invoice date `2026-12-09`, due date `2027-01-08`, PO `CC-PO-7799`, `INR`, 2 line items (`Water purifier filters` `2000.00` + `Installation service` `500.00` = `2500.00`), while the stated document totals were `subtotal: 2700.0`, `total_tax: 486.0`, `grand_total: 3100.0`.
   - **Initial validation**: `error` with 3 errors (`subtotal_check`: `2500.00` vs `2700.00`; `tax_calculation`: `450.00` vs `486.00`; `grand_total_check`: `2700.00 + 486.00 = 3186.00` vs `3100.00`).
   - **Human corrections & review history**: At `07:01:44 UTC`, `Accounts Clerk` saved 3 corrections (`save_corrections`): `subtotal: 2700.0 -> 2500.0`, `total_tax: 486.0 -> 450.0`, `grand_total: 3100.0 -> 2950.0` (`is_human_corrected: true`). Re-validation passed (`validation_status: "valid"`), while `raw_extracted_json` kept the original extracted totals (`2700.0`, `486.0`, `3100.0`). At `07:02:26 UTC`, `Accounts Clerk` flagged it (`flag_for_review`, `review_status: "flagged"`, `needs_human_review: true`).

---

## Historical Test Runs vs. Current Database State

An earlier version of this verification log (written on `2026-12-12`) reported an 8-invoice dashboard run (`total_invoices: 8`) and referenced tests with `Oakwood Grounds Maintenance Ltd` (`02_scanned_blurry_invoice.png`), `Metro Transit Maintenance Ltd` (`02_scanned_style_test.pdf`), `Midland Street Lighting Co` (`03_missing_fields_invoice.pdf`, allegedly patched with `MSL-2026-990`), `Severn Waste Logistics Ltd` (`04_incorrect_totals_invoice.pdf`), and `Thames Valley Civil Works Limited` (`05_duplicate_invoice.pdf`), plus a separate `fallback_rule_based` check on `01_clear_standard_invoice.pdf`.

To keep this log strictly factual:
- **Separate / temporary databases**: Those earlier live runs are **not** stored in the current `backend/storage/invoices.db` or `backend/storage/uploads/` (they appear to have been run against a separate or temporary database, or before the current `invoices.db` was created). That does not mean those earlier runs were invalid, only that their live records are not preserved in the current workspace database for direct inspection.
- **Discrepancy corrected (`Midland Street Lighting Co` vs. `Metro Tech Distributors`)**: In the current workspace database, `03_missing_fields_invoice.pdf` is **Invoice #4 (`Metro Tech Distributors`)**, which was **flagged for review without any `PATCH` field edits**. Meanwhile, `Midland Street Lighting Co` is the synthetic fixture in `sample_invoices/03_missing_fields_invoice.pdf` (generated by `scripts/generate_test_invoices.py`), and it is tested—including a `PATCH` setting `invoice_number: "INV-2026-MID-01"`, **not** `"MSL-2026-990"`—inside the automated `pytest` suite (`test_end_to_end_synthetic_invoices_and_human_review`) using `llm_provider="none"`. Similarly, `Oakwood Grounds Maintenance Ltd`, `Severn Waste Logistics Ltd`, and `Thames Valley Civil Works` are the synthetic `sample_invoices/` files tested in `pytest`.

---

## Coverage Summary Across the Five Required Invoice Scenarios

| Scenario | Current `backend/storage/invoices.db` Evidence (Live Groq) | Automated `pytest` Evidence (`test_invoice_system.py`) | Status & Gaps |
| --- | --- | --- | --- |
| 1. Clear standard invoice | **Yes** — Invoice #1 (`01_clear_standard_invoice.pdf`, Aarav Office Supplies, `valid`, marked `ready_for_approval`) | **Yes** — `01_normal_invoice.pdf` (fallback) and mocked Groq test (`test_groq_pipeline_still_runs_validation_duplicates_and_human_review`) | **Verified** (live Groq + automated fallback/mocked tests) |
| 2. Scanned invoice (OCR) | **Yes** — Invoice #2 (`02_scanned_style_invoice.pdf`, BluePeak Facility Services, `windows_ocr_fallback` + `llm_groq`, `warning`, `reviewed`) | **Yes** — `02_scanned_blurry_invoice.png` and temporary `scanned_style.pdf` (`windows_ocr_fallback` + `fallback_rule_based`) | **Verified via `Windows.Media.Ocr`**; native **Tesseract** (`tesseract_ocr`) was not tested locally because `tesseract.exe` is not installed on this machine |
| 3. Missing fields invoice | **Yes** — Invoice #4 (`03_missing_fields_invoice.pdf`, Metro Tech Distributors, missing `invoice_number`, `error`, `flagged`) | **Yes** — `03_missing_fields_invoice.pdf` (Midland Street Lighting Co, `PATCH` to `INV-2026-MID-01`, `ready_for_approval`) | **Verified** (live DB flagged as-is; `PATCH` + raw JSON preservation verified in `pytest` and on Invoice #5) |
| 4. Incorrect totals invoice | **Yes** — Invoice #5 (`04_incorrect_totals_invoice.pdf`, ClearFlow Equipment Co., 3 math errors caught, then human-corrected via `PATCH` and `flagged`) | **Yes** — `04_incorrect_totals_invoice.pdf` (Severn Waste Logistics Ltd) and `test_validation_calculations_and_tolerance` | **Verified** (live Groq + human correction + automated unit/integration tests) |
| 5. Duplicate invoice | **Yes (exact duplicate)** — Invoice #3 (`02_scanned_style_invoice.pdf` matching Invoice #2 `BluePeak Facility Services` / `BPFS/26/889`) | **Yes (exact & possible)** — `05_duplicate_invoice.pdf` (exact) and `06_possible_duplicate_missing_invno.pdf` (possible duplicate when invoice number is missing) | **Exact duplicate verified live & in `pytest`**; **possible duplicate** (`06_possible_duplicate_missing_invno.pdf` and missing-vendor rule) verified in `pytest` only, not in current `invoices.db` |

### Remaining Unverified Paths Locally

- **Native Tesseract OCR (`tesseract_ocr`)**: Not exercised locally on Windows because `tesseract.exe` is absent (`backend/Dockerfile` installs `tesseract-ocr` for Linux containers).
- **Non-Groq LLM providers**: `openai`, `gemini`, and custom `openai_compatible` live API calls were not run against live keys (`openai` schema handling was only tested with mocks in `pytest`).
- **Encrypted PDF upload rejection**: Implemented in `backend/app/services/file_security.py` (`doc.is_encrypted`), though not currently covered by an automated test case in `test_invoice_system.py` or a live upload record.
