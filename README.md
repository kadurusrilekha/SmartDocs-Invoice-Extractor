# Council Invoice Processing & Verification System: Sri Lekha Kaduru

I built this full-stack web application to help a city council's accounts team process supplier invoices faster and catch mistakes before any payment is approved.

---

### The problem, in my words

When a city council receives invoices from suppliers, someone in the accounts team usually has to open each PDF or scanned image and type details like the vendor name, invoice number, dates, tax, and total into a system by hand.

Doing this manually takes a lot of time, and it is easy to make small mistakes—such as typing a wrong number, missing a required field, or overlooking a math error on a supplier's bill. Another big risk is paying the same invoice twice if a supplier sends it again or submits a slightly renamed copy.

At the same time, software should not blindly approve invoices for payment on its own. An automated tool can read the document, check the math, and warn about possible duplicates, but a real person still needs to look at the original invoice, confirm the details, fix anything that looks wrong, and make the final decision.

---

### Questions I asked (and the answers), and questions I'd still ask

Before writing code, I broke down the requirements into practical questions about how a council team actually handles invoices. Since I did not have direct access to a real council finance team for this project, I separated the decisions I made for this build from the open questions I would still ask them before putting it into production. (More detail is also recorded in [QUESTIONS_AND_ASSUMPTIONS.md](QUESTIONS_AND_ASSUMPTIONS.md).)

**Questions I answered with clear implementation decisions for this version:**

- **Which file types should be accepted?** I decided to support PDF, JPG, JPEG, and PNG files up to 15 MB, including multi-page PDFs treated as one invoice, while rejecting encrypted or password-protected PDFs on upload.
- **How should the app handle missing or unreadable fields?** Instead of guessing values, I decided the extractor must leave missing fields empty (`null`, shown as `Missing` in the UI) and flag the invoice for human review.
- **What happens if an invoice looks like a duplicate?** I decided the system should never delete or reject an invoice automatically. It flags the match, shows which existing invoice it matches and why, and lets a person decide.
- **Who approves payments?** Nobody inside this app triggers a bank transfer or payment. A reviewer can mark an invoice as reviewed or ready for approval, and that status is saved for audit purposes only.

**Questions I would still ask the council team:**

- Do suppliers also send invoices as Word files, spreadsheets, email attachments (`.eml`), or e-invoices, and can one PDF contain several separate invoices bundled together?
- Are Purchase Order (PO) numbers and VAT/tax IDs required for every supplier invoice, or are utilities and small grants exempt?
- How should the system treat negative credit notes, or an invoice number that a supplier reuses in a new financial year?
- What rounding tolerance (for example `0.01` or `0.02`) and mixed VAT rates does the council's audit policy allow?
- Can invoice text be sent to an external AI API like Groq, or do council data-protection rules require an internal or UK/EU-hosted model?
- Which accounting or ERP system (such as SAP, Oracle, Unit4, or Civica) should "Ready for Approval" invoices export to, and how many approval levels are needed?

---

### Assumptions I made

While building the application, I worked with these practical assumptions:

- **Supported invoice file formats:** Suppliers upload single-invoice files in `PDF`, `JPG`, `JPEG`, or `PNG` format up to `15 MB`. Multi-page PDFs are treated as pages of the same invoice, and encrypted or password-protected PDFs are rejected (`400`).
- **Invoice fields to extract:** I treated five fields as required for a clean check: `vendor_name`, `invoice_number`, `invoice_date`, `currency`, and `grand_total`. I also extract `vendor_address`, `vendor_tax_id`, `due_date`, `po_number`, `subtotal`, `total_tax`, and each line item (`description`, `quantity`, `unit_price`, `tax_rate`, `line_total`) when present.
- **Validation and calculation rules:** Every invoice is checked for required fields, valid `YYYY-MM-DD` dates (`due_date` cannot be earlier than `invoice_date`, and dates before 2000 or more than 30 days in the future raise warnings), line-item math (`quantity * unit_price == line_total` within a configurable `+/- 0.02` rounding tolerance), subtotal matching the sum of line-item totals when both are present, tax math, `subtotal + total_tax == grand_total` (or line-item sum + tax when subtotal is missing), valid currency codes/symbols, and OCR/missing-metadata warnings.
- **Duplicate detection approach:** Each uploaded invoice is compared against all invoices already stored in the local SQLite database. An **exact duplicate** matches on normalized vendor name (lowercased, punctuation removed, and company endings like `Ltd`, `Limited`, `Inc`, or `LLC` stripped) plus normalized invoice number. A **possible duplicate** flags identical file bytes (`SHA-256` hash), matching vendor + invoice date + grand total when the invoice number is missing or different, a similar vendor name (at least 82% match) with matching invoice number or date and total, or matching normalized invoice number + invoice date + grand total when vendor information is unavailable or failed OCR on one side.
- **When an invoice needs human review:** Every uploaded invoice starts with human review required (`needs_human_review = true`). Any missing field, math error, OCR warning, or duplicate match keeps it clearly highlighted for review.
- **Role of the person reviewing invoices:** The accounts clerk opens the invoice review page, looks at the rendered image of the original document next to the extracted form, fixes any wrong or missing values, enters their name and notes, and saves the action (`Save Corrections`, `Mark as Reviewed`, `Mark as Ready for Approval`, or `Flag for Further Review`).
- **No payment execution:** This system only extracts, validates, and tracks review history. It does not authorize or execute any payments.

---

### What I built and how to run it

I built a database-driven web application with a **React + TypeScript + Vite** frontend and a **FastAPI + Python + SQLite** backend. There are no hardcoded invoice results, static dashboard counters, or fake API responses—every count, search result, validation check, and duplicate check comes directly from the uploaded files and the records saved in SQLite (`backend/storage/invoices.db`).

#### Main features I implemented

- **Upload and secure storage (`/upload`):** Drag-and-drop or file picker supporting `PDF`, `JPG`, `JPEG`, and `PNG` up to `15 MB`. The backend checks file extensions, magic bytes, and file structure (rejecting encrypted PDFs), calculates a `SHA-256` hash, and saves files under `backend/storage/uploads/` using random UUID names outside any public folder.
- **Reading digital PDFs and scanned invoices (OCR):**
  - For normal digital PDFs, `PyMuPDF` reads the embedded text directly.
  - For scanned PDFs (pages with very little embedded text) and image files (`JPG`, `PNG`), the app converts pages into images, improves contrast and orientation using `Pillow`, and runs OCR (Optical Character Recognition, which reads text out of images). It uses `Tesseract OCR` (`pytesseract`) as the primary engine, and on Windows machines where Tesseract is not installed, it uses Windows built-in `Windows.Media.Ocr` as a clearly labelled fallback (`windows_ocr_fallback`, leaving `ocr_quality_score` as `null`, shown as `Not Available` in the UI).
- **Extracting structured invoice data with Groq AI (and honest fallback):**
  - When `GROQ_API_KEY` is set in `backend/.env` (with `LLM_PROVIDER=auto` or `groq`), the backend sends the extracted text to Groq's OpenAI-compatible API (defaulting to `openai/gpt-oss-120b`, with automatic `/models` lookup and retry if a configured model is unavailable on OpenAI-compatible providers like `groq`, `openai`, or `openai_compatible`) and validates the JSON response against a strict Pydantic schema (`ExtractedInvoiceSchema`). It also supports `gemini` (via Google's `generateContent` endpoint directly, without `/models` auto-discovery).
  - If no API key is configured or the AI provider cannot be reached, the app runs a local rule-based parser (`fallback_rule_based`) that handles standard labelled invoices, stacked tables, and common currencies (`GBP`, `INR`, `USD`, `EUR`, and others). In fallback mode, field confidence scores stay empty (`null`, shown as `Not Available`) instead of inventing fake scores.
- **Validation and duplicate checks:** After extraction, the backend runs 8 deterministic validation checks and compares the invoice against all other records in SQLite for exact or possible duplicates.
- **Side-by-side human review and audit trail (`/invoices/:id`):** Displays safe PNG page previews (served on demand through `/api/invoices/{id}/preview?page=N`) next to an editable form for header fields and line items. The original raw extraction JSON (`raw_extracted_json`) is never overwritten; instead, human edits update the active invoice fields and log every `before -> after` change and review decision in the `human_review_history` table.
- **Live dashboard (`/`) and searchable invoice history (`/invoices`):** The dashboard queries SQLite directly for total invoices, successfully extracted invoices, pending human reviews, possible/exact duplicates, validation errors, ready-for-approval invoices, and recent activity. The history page lets you search by text and filter by processing status, review status, validation status, and duplicate status.

#### Tech stack & project layout

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS 3, React Router, Lucide React
- **Backend:** Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite (with foreign keys enabled)
- **Document & AI tools:** PyMuPDF (`pymupdf`), Pillow, `pytesseract` (plus `Windows.Media.Ocr` fallback on Windows), `openai` SDK / `httpx`
- **Testing:** `pytest`, FastAPI `TestClient`, ReportLab + Pillow synthetic invoice generator

```text
SmartDocs-Invoice-Extractor/
├── backend/
│   ├── app/
│   │   ├── config.py               # Settings, .env loading, AI & OCR detection
│   │   ├── database.py             # SQLite setup with foreign keys enabled
│   │   ├── main.py                 # FastAPI app, CORS, table creation on startup
│   │   ├── models.py               # 6 SQLite tables (invoices, line items, extraction, validation, duplicates, audit log)
│   │   ├── schemas.py              # Pydantic schemas for API and AI JSON output
│   │   ├── routes/
│   │   │   ├── dashboard.py        # /api/dashboard, /api/system/status, /api/health
│   │   │   └── invoices.py         # Upload, process, preview, patch, validate, duplicates, review, history
│   │   └── services/
│   │       ├── file_security.py    # Magic-byte checks, safe filenames, PNG page rendering
│   │       ├── ocr_service.py      # PyMuPDF text + Pillow cleanup + Tesseract / Windows OCR
│   │       ├── ai_extractor.py     # Groq/LLM JSON extraction + rule-based fallback
│   │       ├── validation_service.py
│   │       ├── duplicate_service.py
│   │       └── processor.py        # Full upload-to-database processing pipeline
│   ├── tests/
│   │   └── test_invoice_system.py  # Automated pytest unit and integration tests
│   ├── Dockerfile                  # Container setup with tesseract-ocr installed
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── api/client.ts           # Typed API client + upload progress tracking
│   │   ├── components/             # Layout, StatCard, StatusBadge, Feedback
│   │   ├── pages/                  # DashboardPage, UploadPage, HistoryPage, InvoiceDetailPage
│   │   ├── types/invoice.ts
│   │   └── utils/format.ts
│   ├── vercel.json                 # SPA routing config for static hosting
│   └── .env.example
├── sample_invoices/                # 6 synthetic test invoices (PDF + scanned PNG)
├── scripts/
│   └── generate_test_invoices.py   # Script to regenerate synthetic test invoices
├── render.yaml                     # Render deployment blueprint
├── QUESTIONS_AND_ASSUMPTIONS.md
├── VERIFICATION_LOG.md
└── AI_USAGE.md
```

#### How to run it locally

**1. Backend setup (Windows PowerShell)**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` to configure your AI key (keep `.env` out of Git so your key stays private):

```env
LLM_PROVIDER=auto            # auto uses Groq first when GROQ_API_KEY is set; options: auto | groq | openai | gemini | openai_compatible | none
GROQ_API_KEY=your_key_here   # optional; without a key, the app uses fallback_rule_based extraction
```

Other helpful settings in `backend/.env`:
- `TESSERACT_CMD`: optional path to `tesseract.exe` on Windows if it is not on your `PATH` (if omitted on Windows, the app falls back to Windows Media OCR when `ENABLE_WINDOWS_OCR_FALLBACK=true`).
- `VALIDATION_ROUNDING_TOLERANCE`: defaults to `0.02`.
- `DATABASE_URL`: defaults to `sqlite:///./storage/invoices.db`.

Start the FastAPI backend:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Once running, the API docs are available at `http://127.0.0.1:8000/docs`.

**2. Frontend setup (in a second terminal)**

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser. Vite automatically forwards `/api/*` requests to `http://127.0.0.1:8000`.

**3. Generate sample invoices and run automated tests**

```powershell
python scripts/generate_test_invoices.py
cd backend
.\.venv\Scripts\python.exe -m pytest -v tests/test_invoice_system.py
```

#### Production build notes

- **Frontend build:** Run `npm ci` and `npm run build` inside `frontend/`. This creates `frontend/dist`. If hosted separately from the backend, set `VITE_API_BASE_URL` (see `frontend/.env.example`) to your backend URL.
- **Backend container:** [backend/Dockerfile](backend/Dockerfile) installs `tesseract-ocr` on Linux and runs `uvicorn app.main:app --host 0.0.0.0 --port 8000`, and [render.yaml](render.yaml) is included as a blueprint.
- **Note on hosting and current status:** Free container tiers usually have temporary storage, so SQLite and uploaded files would reset when a container restarts unless moved to PostgreSQL and private object storage. I have verified this project locally only—it is not deployed to a public URL.

---

### How I checked it works

I tested the project using both automated tests and live invoice runs against FastAPI, SQLite, Groq AI (`openai/gpt-oss-120b`), Windows Media OCR fallback, and the rule-based fallback. Every result below comes directly from [VERIFICATION_LOG.md](VERIFICATION_LOG.md), the inspected `backend/storage/invoices.db` database, and the commands run on `2026-12-13`.

#### Automated tests and build checks

- **Backend `pytest` suite (`.\backend\.venv\Scripts\python.exe -m pytest -v backend\tests\test_invoice_system.py`):** **10 passed** in `13.59s`. These tests run against temporary SQLite databases (`tmp_path`) with AI disabled (`llm_provider="none"`) or mocked, while exercising real `PyMuPDF` and `windows_ocr_fallback` reading. They cover vendor/invoice normalization, rule-based fallback extraction (GBP and INR), AI JSON schema validation and bad-JSON handling, Groq fallback when the API is unavailable, calculation and rounding tolerance checks, upload security rejections, OCR triggering on a scanned PDF, and the end-to-end synthetic `sample_invoices/` + human review API flow.
- **Frontend build (`npm --prefix frontend run build`):** Passed (`tsc -b && vite build`, `1592` modules transformed in `10.73s`, producing `dist/assets/index-HCRt3mz8.js` at `254.15 kB` and `dist/assets/index-DEWfqgII.css` at `20.15 kB`).

#### Live testing across the five invoice scenarios

Before live Groq extraction worked cleanly, the very first upload of Invoice #1 (`2026-12-12 16:17:04 UTC`) hit `404 NotFoundError` (`model_not_found`) on `llama-3.3-70b-versatile` and fell back to `fallback_rule_based`. I fixed this by changing the default Groq model in [backend/app/config.py](backend/app/config.py) to `openai/gpt-oss-120b`, adding `/models` auto-discovery and retry for OpenAI-compatible providers in [backend/app/services/ai_extractor.py](backend/app/services/ai_extractor.py), and updating the fallback parser and validator to handle `INR` (`₹`) and stacked currency-prefixed totals.

Also, `tesseract.exe` is not installed on my Windows laptop, so local OCR ran through `windows_ocr_fallback` (`Windows.Media.Ocr`).

**Current SQLite database vs. historical test notes:** The current workspace database (`backend/storage/invoices.db`) contains **5 processed invoices (IDs 1–5)**—IDs 1–4 added on `2026-12-12` and ID 5 added on `2026-12-13`. Its current live dashboard counts are `total_invoices: 5`, `successfully_extracted: 5`, `pending_human_review: 3`, `possible_duplicates: 1`, `validation_errors: 1`, and `ready_for_approval: 1`. Earlier log notes that mentioned 8 invoices and records such as `Oakwood Grounds Maintenance Ltd`, `Metro Transit Maintenance Ltd`, `Midland Street Lighting Co` (`MSL-2026-990`), `Severn Waste Logistics Ltd`, and `Thames Valley Civil Works` are **not** stored in the current `backend/storage/invoices.db` (those earlier live checks likely used a separate or temporary database, while the synthetic `Oakwood`, `Midland`, `Severn`, and `Thames Valley` files remain covered by the automated `pytest` suite).

Here is the verified evidence across the five invoice scenarios:

1. **Clear standard invoice (`01_clear_standard_invoice.pdf` — Invoice #1, `Aarav Office Supplies`)**
   - **What I tested:** Uploaded `01_clear_standard_invoice.pdf` into `backend/storage/invoices.db` and reprocessed it via `pymupdf_text` + live Groq (`openai/gpt-oss-120b`) after fixing the model config.
   - **What the app extracted/detected:** Extracted `Aarav Office Supplies`, address, tax ID (`36AABCA1234D1Z5`), invoice number `AOS-2026-1042`, invoice date `2026-12-10`, due date `2027-01-09`, PO `CC-PO-7781`, currency `INR`, 2 line items (`2500.00` + `600.00`), subtotal `3100.00`, total tax `558.00`, and grand total `3658.00`. Validation passed (`valid`) and duplicate status returned `none`.
   - **What worked and needed review:** All fields and totals matched the PDF, and it stayed flagged for human review until `Accounts Clerk` marked it `reviewed` and then `ready_for_approval`.

2. **Scanned invoice (`02_scanned_style_invoice.pdf` — Invoice #2, `BluePeak Facility Services`, plus `pytest` OCR tests)**
   - **What I tested:** Uploaded `02_scanned_style_invoice.pdf` (an image-only scanned PDF) through the live FastAPI + Groq pipeline; blurry PNG `02_scanned_blurry_invoice.png` and a temporary image-only PDF are also covered in `pytest` (`fallback_rule_based`).
   - **What the app extracted/detected:** Detected `scanned_pdf` (`ocr_used: true`), read text via `windows_ocr_fallback` (`ocr_quality_score: null`), and extracted `BluePeak Facility Services`, GSTIN `36AABCB5678EIZ2`, `BPFS/26/889`, `INR`, 2 line items (`3400.00` + `1200.00`), subtotal `4600.00`, total tax `828.00`, and grand total `5428.00`.
   - **What worked and needed review:** Scanned-PDF detection triggered OCR automatically and raised `validation_status: "warning"` with the Windows Media OCR fallback warning; `Accounts Clerk` checked the scan and marked it `reviewed`.

3. **Invoice with missing fields (`03_missing_fields_invoice.pdf` — Invoice #4, `Metro Tech Distributors`, plus `pytest` `Midland Street Lighting Co` test)**
   - **What I tested:** Uploaded `03_missing_fields_invoice.pdf` through the live Groq pipeline in `backend/storage/invoices.db` (and tested the synthetic `Midland Street Lighting Co` fixture in `pytest`).
   - **What the app extracted/detected:** In `invoices.db`, Groq extracted `Metro Tech Distributors`, `INR`, `invoice_date: 2026-12-08`, 1 line item (`1200.00`), subtotal `1200.00`, total tax `216.00`, and grand total `1416.00`, while keeping `invoice_number`, `vendor_tax_id`, `due_date`, and `po_number` as `null` without guessing.
   - **What worked and needed review:** Validation returned `error` (`Missing required invoice field(s): invoice_number.`). Invoice #4 was **not patched** (`is_human_corrected: false`)—instead, `Accounts Clerk` flagged it (`flag_for_review`) noting those fields were missing from the original document. (Human field patching via `PATCH` is verified on Invoice #5 in `invoices.db` and on `Midland Street Lighting Co`—setting `INV-2026-MID-01`—inside `pytest`.)

4. **Invoice with incorrect totals (`04_incorrect_totals_invoice.pdf` — Invoice #5, `ClearFlow Equipment Co.`)**
   - **What I tested:** Uploaded `04_incorrect_totals_invoice.pdf` on `2026-12-13` into `backend/storage/invoices.db` (and tested `Severn Waste Logistics Ltd` in `pytest`).
   - **What the app extracted/detected:** Groq extracted `ClearFlow Equipment Co.`, `CFE-INV-332`, `INR`, 2 line items (`2000.00` + `500.00` = `2500.00`), and the document's stated totals `subtotal: 2700.0`, `total_tax: 486.0`, and `grand_total: 3100.0`.
   - **What worked and needed review:** Validation returned `error` and caught all three mismatches (`subtotal_check`: `2500.00` vs. `2700.00`; `tax_calculation`: `450.00` vs. `486.00`; `grand_total_check`: `2700.00 + 486.00 = 3186.00` vs. `3100.00`). `Accounts Clerk` then saved 3 corrections via `PATCH` (`2500.0` / `450.0` / `2950.0`), which kept the original `raw_extracted_json` intact, re-validated as `valid`, and flagged it for review.

5. **Duplicate invoice (re-upload of `02_scanned_style_invoice.pdf` — Invoice #3, plus `pytest` exact & possible duplicate tests)**
   - **What I tested:** Re-uploaded `02_scanned_style_invoice.pdf` into `backend/storage/invoices.db` after Invoice #2 was already stored. (`05_duplicate_invoice.pdf` and `06_possible_duplicate_missing_invno.pdf` are verified in `pytest`.)
   - **What the app extracted/detected:** Flagged Invoice #3 as `exact_duplicate` matching Invoice #2 (`bluepeak facility` + `BPFS26889`, plus `invoice_date`, `grand_total`, and `file_sha256`) and set `review_status: "flagged"`.
   - **What worked and needed review:** Duplicate matching flagged the re-upload without deleting or blocking it so a reviewer can decide.

**Remaining local limitations & unverified paths:**
- Native `Tesseract` OCR (`tesseract_ocr`) was not exercised locally because `tesseract.exe` is not installed on this Windows host (`backend/Dockerfile` installs `tesseract-ocr` for Linux).
- Live `OpenAI`, `Gemini`, and custom `openai_compatible` APIs were not tested against live keys (only `groq` live and mocked OpenAI/Groq calls in `pytest`).
- Possible duplicate detection when invoice number or vendor name is missing (`06_possible_duplicate_missing_invno.pdf` and the missing-vendor rule) is verified in `pytest` or by code inspection, not in `backend/storage/invoices.db`.
- Encrypted PDF rejection is implemented in [file_security.py](backend/app/services/file_security.py) (`doc.is_encrypted`), though not yet covered by a dedicated `pytest` test or live upload.

---

### How I used AI tools

I used AI in two distinct ways in this project: as an assistant while building and debugging, and inside the application itself for invoice extraction. (This is also documented in [AI_USAGE.md](AI_USAGE.md).)

- **Inside the application (Groq AI):** When `GROQ_API_KEY` is configured, the backend sends extracted document text to Groq (`openai/gpt-oss-120b`) so the app can pull structured JSON fields (vendor details, dates, currency, line items, and totals) from different invoice layouts. Groq only reads the text and returns structured JSON—validation, duplicate matching, and human review rules all run in deterministic Python code, and if Groq is unavailable, the rule-based fallback takes over.
- **During development (Antigravity coding assistant):**
  - **Planning and understanding:** Helped me organize the SQLite data model, validation rules, duplicate matching rules, and discovery questions in [QUESTIONS_AND_ASSUMPTIONS.md](QUESTIONS_AND_ASSUMPTIONS.md) around how accounts payable teams verify invoices.
  - **Writing and improving code:** Helped me build and refine the FastAPI backend, SQLite tables, Pydantic schemas, OCR pipeline (`PyMuPDF`, `Pillow`, `Tesseract` + `Windows.Media.Ocr` fallback), React/Tailwind frontend, and dynamic multi-currency / stacked-table fallback parsing (such as supporting `INR` and comma-formatted totals).
  - **Debugging issues:** Helped me investigate why Groq initially returned a `404 model_not_found` error, add `/models` auto-discovery and retry for OpenAI-compatible providers (not Gemini), fix relative SQLite database path handling (`BACKEND_ROOT`), and refine scanned-PDF detection.
  - **Improving the UI:** Helped me keep the dashboard, upload progress, history filters, side-by-side review screen, and plain-language messages (`utils/plainLanguage.ts`, including `"Not Available"` for missing scores) clean and aligned with backend status fields.
  - **Testing and fixing problems:** Assisted with creating `scripts/generate_test_invoices.py`, writing `pytest` cases, and running the `pytest`, `vite build`, OCR, and SQLite checks directly in the workspace.

---

### What I'd do next with more time

If I had more time to take this project further, here are the practical improvements I would focus on:

- **Improve OCR on low-quality scans:** Test and tune image preprocessing and native `Tesseract` layouts for skewed, faded, stamped, or low-resolution supplier scans, and compare Tesseract vs. Windows OCR results side by side.
- **Support more invoice formats and languages:** Add support for multi-invoice PDF splitting, email attachments, e-invoice XML formats (like UBL/Peppol), and non-English council supplier invoices.
- **Add login and role-based access:** Integrate proper authentication (such as SSO) and separate roles for uploaders, accounts reviewers, senior approvers, and read-only auditors instead of a single-user clerk name box.
- **Test with more real-world invoice layouts:** Collect a wider variety of messy, multi-page, and multi-column supplier templates to stress-test both Groq prompts and the rule-based fallback parser.
- **Prepare for production deployment and security:** Move from local SQLite and local disk storage to PostgreSQL and encrypted private object storage, add export adapters for council ERP systems, and support self-hosted/local LLMs if data-residency rules require it.

---

### Demo: 3–5 minute video

Demo video: https://drive.google.com/file/d/1IvUBA4yG7k7Nvzo3G7fZbxCzdd5yvFBT/view?usp=drivesdk

In the 3–5 minute walkthrough video, I will demonstrate the full end-to-end workflow running locally:

1. Open the application and show the dashboard with live counts from SQLite.
2. Upload an invoice from the upload page.
3. Show the extracted invoice details (vendor info, dates, line items, and totals).
4. Show the validation check results and duplicate detection flags.
5. Open the invoice review screen and demonstrate human review (comparing against the document preview, editing a field, and saving a review action).
6. Show the searchable invoice history and the updated dashboard statistics reflecting the database changes.
