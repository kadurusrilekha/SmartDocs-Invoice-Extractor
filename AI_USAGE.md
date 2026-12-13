# AI Usage & Engineering Transparency

## 1. AI Tools Used During Development

- **AI Coding Assistant**: I used Antigravity (Google DeepMind's coding assistant) across this project to help design, build, test, debug, and refine the application.
- **Hands-On Verification**: I ran the backend `pytest` suite, frontend TypeScript/Vite build (`tsc -b && vite build`), live Groq API extraction runs, Windows OCR fallback runs, and SQLite database checks directly in this workspace and inspected the actual outputs.

## 2. How AI Assisted Across the Project

Based on the project's codebase and history, AI assisted in these areas:

- **Planning & requirements discovery**: Helped structure the discovery questions and engineering assumptions in `QUESTIONS_AND_ASSUMPTIONS.md` around council accounts payable workflows.
- **Backend & database design**: Helped build the FastAPI backend (`backend/app/main.py`, `config.py`, `routes/dashboard.py`, `routes/invoices.py`) and the 6-table SQLite schema with foreign keys enabled (`database.py`, `models.py`), Pydantic v2 schemas (`schemas.py`), upload security checks (`file_security.py`), and the end-to-end processing pipeline (`processor.py`).
- **Document reading & OCR**: Helped implement `ocr_service.py` using `PyMuPDF` for digital PDFs, `Pillow` image preprocessing and quality diagnostics, `Tesseract OCR` (`pytesseract`) as primary OCR, and `Windows.Media.Ocr` as the Windows fallback.
- **Validation & duplicate detection**: Helped write the 8 deterministic validation checks in `validation_service.py` (required fields, date logic, line-item math, subtotal, tax calculation, grand total, currency consistency, and readability/missing fields) and the 5 duplicate matching rules plus vendor/invoice-number normalization in `duplicate_service.py`.
- **Frontend & UI improvements**: Helped build the React + TypeScript + Tailwind CSS pages (`DashboardPage.tsx`, `UploadPage.tsx`, `HistoryPage.tsx`, `InvoiceDetailPage.tsx`), typed API client (`api/client.ts`), status badges, and plain-language helpers (`utils/plainLanguage.ts`) that translate backend technical messages into clear wording for accounts clerks.
- **Testing & debugging**:
  - Helped create `scripts/generate_test_invoices.py` and the `pytest` suite in `backend/tests/test_invoice_system.py`.
  - Diagnosed the Groq `404 NotFoundError` (`model_not_found`) on `llama-3.3-70b-versatile`, changed the default Groq model in `config.py` to `openai/gpt-oss-120b`, and added `/models` lookup + retry for OpenAI-compatible providers in `ai_extractor.py`.
  - Updated `fallback_rule_based_extract` and `validation_service.py` to handle `INR` (`₹`), stacked currency-prefixed totals (`INR 3,100.00`), comma-formatted numbers, and additional ISO-4217 currencies without hardcoding invoice data.
  - Fixed relative SQLite `DATABASE_URL` resolution against `BACKEND_ROOT` in `config.py` and refined scanned-PDF detection in `ocr_service.py`.

## 3. How the Groq Invoice Extraction Pipeline Works in the App

1. **Text Acquisition (`ocr_service.py`)**:
   - Digital PDFs are read directly via `PyMuPDF` (`page.get_text("text")`).
   - Scanned PDFs (pages with fewer than 40 non-whitespace characters, or pages containing embedded images with fewer than 150 non-whitespace characters) are rendered at 250 DPI via `PyMuPDF` and passed through `Pillow` preprocessing and OCR (`tesseract_ocr` primary; `windows_ocr_fallback` via `Windows.Media.Ocr` on Windows hosts without Tesseract).
   - Image uploads (`.jpg`, `.jpeg`, `.png`) go straight through `Pillow` preprocessing and OCR.
2. **Structured Extraction (`ai_extractor.py`)**:
   - **Primary Groq / LLM Mode**: When `GROQ_API_KEY` is configured (`LLM_PROVIDER=auto` or `groq`), the backend sends the extracted text to Groq's OpenAI-compatible endpoint (`https://api.groq.com/openai/v1`, default model `openai/gpt-oss-120b`, `temperature=0.0`, JSON mode) with strict rules to return valid JSON and keep missing or unreadable fields as `null`. The response is validated against `ExtractedInvoiceSchema` (Pydantic).
   - **Model Discovery & Retry (OpenAI-Compatible Providers Only)**: If `NotFoundError` occurs for a configured model on OpenAI-compatible providers (`groq`, `openai`, or `openai_compatible`), `_discover_available_chat_model` queries the provider's `/models` endpoint, picks an enabled chat model, and retries once. This automatic model discovery and retry applies only to OpenAI-compatible providers—not `gemini`, which calls Google's `generateContent` REST endpoint directly.
   - **Rule-Based Fallback (`fallback_rule_based`)**: Runs when no API key is configured (`none`) or when the AI provider is unreachable. It records the exact reason in `extraction_notes` and leaves all `field_confidences` as `null`. In the UI (`InvoiceDetailPage.tsx` and `DashboardPage.tsx`), missing confidence or OCR quality scores display as **`Not Available`**.
3. **Deterministic Checks & Human-in-the-Loop Controls**:
   - After extraction, validation and duplicate checks always run in deterministic Python code—not in the LLM.
   - The original extraction JSON is saved unchanged in `extraction_results.raw_extracted_json`. Human edits update the active `invoices` and `invoice_line_items` tables and record every `before -> after` change and review decision in `human_review_history`. The app never approves or sends payments automatically.

## 4. What I Verified Directly

- **Current SQLite database (`backend/storage/invoices.db`)**: Contains 5 processed invoices (IDs 1–5) run through the live local pipeline with Groq (`openai/gpt-oss-120b`):
  - **ID 1 (`01_clear_standard_invoice.pdf`)**: `Aarav Office Supplies` (`INR`, `3100.00` / `558.00` / `3658.00`), initially hit `NotFoundError` before the fix (falling back to `fallback_rule_based`), then reprocessed cleanly with `llm_groq` (`valid`) and marked `ready_for_approval`.
  - **ID 2 (`02_scanned_style_invoice.pdf`)**: `BluePeak Facility Services`, scanned PDF read via `windows_ocr_fallback` + `llm_groq` (`warning` due to Windows OCR fallback notice), marked `reviewed`.
  - **ID 3 (`02_scanned_style_invoice.pdf`)**: Re-upload detected as `exact_duplicate` against Invoice #2 and `flagged` for review.
  - **ID 4 (`03_missing_fields_invoice.pdf`)**: `Metro Tech Distributors`, left missing `invoice_number`, `vendor_tax_id`, `due_date`, and `po_number` as `null`, raised validation `error`, and was `flagged` for review (not patched).
  - **ID 5 (`04_incorrect_totals_invoice.pdf`)**: `ClearFlow Equipment Co.`, raised 3 math errors on initial extraction (`2700.0` / `486.0` / `3100.0` vs. line items totaling `2500.0`), then had 3 corrections saved via `PATCH` (`2500.0` / `450.0` / `2950.0`, preserving original `raw_extracted_json`), re-validated as `valid`, and was `flagged` for review.
- **Automated backend tests**: `.\backend\.venv\Scripts\python.exe -m pytest -v backend\tests\test_invoice_system.py` passed **10/10** in `13.59s` (using isolated temp databases, with AI calls disabled or mocked).
- **Frontend production build**: `npm --prefix frontend run build` (`tsc -b && vite build`) passed in `10.73s` (`1592 modules`, producing `dist/assets/index-HCRt3mz8.js` at `254.15 kB`).

## 5. Remaining Limitations

- **Fallback parser on unusual layouts**: When running in `fallback_rule_based` mode without AI, irregular multi-column or unlabelled supplier layouts may still miss fields and need manual entry in the review UI.
- **Local Tesseract OCR not installed**: `tesseract.exe` is not installed on this Windows machine, so local OCR verification used `Windows.Media.Ocr` (`windows_ocr_fallback`), while `backend/Dockerfile` includes `tesseract-ocr` for Linux container deployments.
- **Other LLM providers not live-tested**: Only Groq was verified against a live API key; `openai`, `gemini`, and custom `openai_compatible` live endpoints were not tested against live keys.
