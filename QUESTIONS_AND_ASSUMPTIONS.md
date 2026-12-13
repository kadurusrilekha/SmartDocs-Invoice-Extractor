# Discovery Questions & Documented Assumptions

Before putting an invoice processing system into live use for a city council's accounts payable team, I would confirm the questions below with council finance officers, IT security, and procurement leads.

Since I did not have direct access to a council finance team while building this project, I wrote down both the open questions I would still ask and the practical assumptions I followed in the code.

---

## 1. Supported Invoice Formats & Reading Scanned Documents
**Questions for the Council:**
- Which file formats do suppliers send (PDF, JPG, PNG, TIFF, multi-page PDFs, email `.eml`/`.msg` attachments, or e-invoices like UBL/Peppol XML)?
- Can one PDF contain several separate supplier invoices bundled together?
- What is the maximum page count and file size expected per invoice?
- What should happen if a supplier sends a password-protected or encrypted PDF?

**Assumptions I Adopted:**
- **Single-invoice uploads:** I assumed single-invoice files in **PDF, JPG, JPEG, and PNG** formats up to **15 MB** (`MAX_FILE_SIZE_MB=15`) cover the main workflow.
- **Multi-page PDFs:** Multi-page PDFs are treated as pages of one invoice (text from all pages is extracted and joined for parsing, and the review screen lets you page through previews one page at a time).
- **Encrypted PDFs are rejected:** Password-protected or encrypted PDFs (`doc.is_encrypted`) are rejected on upload with a `400` error (`"Encrypted or password-protected PDFs are not supported."`), because the backend cannot safely extract text or render previews from locked files.
- **Digital text vs. OCR approach:**
  - For digital PDFs, `PyMuPDF` reads embedded text directly (`pymupdf_text`).
  - If a PDF page has fewer than 40 non-whitespace characters—or has embedded images with fewer than 150 non-whitespace characters—it is rendered at 250 DPI and treated as a scanned page (`scanned_pdf`). Uploaded `.jpg`, `.jpeg`, and `.png` files always go through OCR (`image`).
  - Images are cleaned up with `Pillow` (EXIF orientation fix, grayscale conversion, contrast and resolution warnings, upscaling for smaller images, autocontrast, and sharpening).
  - **Primary OCR and Windows fallback:** The app uses **Tesseract OCR** (`pytesseract`, reported as `tesseract_ocr`) as the primary OCR engine and calculates a real mean word confidence score (0–100%, warning if below 65%). On Windows machines where Tesseract is not installed and `ENABLE_WINDOWS_OCR_FALLBACK=true`, it falls back to Windows built-in **`Windows.Media.Ocr`** (`windows_ocr_fallback`), adds a warning telling the reviewer to double-check accuracy, and leaves the OCR quality score blank (`null`, shown as `Not Available` in the UI) rather than guessing a number.

## 2. Languages and Currencies
**Questions for the Council:**
- Are all supplier invoices in English, or do OCR and extraction need to support Welsh, European, or other languages?
- Is the council's base accounting currency GBP, and do foreign-currency supplier invoices (EUR, USD, INR, etc.) need exchange-rate conversion or special flagging?

**Assumptions I Adopted:**
- **Language & currencies:** I assumed invoices are primarily in **English**, with **GBP** as the default council setting (`DEFAULT_CURRENCY=GBP`), while supporting ISO-4217 currency codes (`GBP`, `USD`, `EUR`, `INR`, `AUD`, `CAD`, `NZD`, `CHF`, `JPY`, `SEK`, `NOK`, `DKK`, `SGD`, `AED`, `ZAR`, `HKD`, `CNY`) and common currency symbols (`£`, `$`, `€`, `₹`, `¥`). Extracted currencies are kept as-is and checked for consistency across the document text.

## 3. Duplicate Detection Rules
**Questions for the Council:**
- Should an invoice number reused across different financial years (for example, `INV-001` in 2025 vs. 2026) count as a possible duplicate or a separate bill?
- Should credit notes (negative totals) be excluded or matched differently from standard invoices?
- Should duplicate checks compare against historical paid invoices imported from the council's main ERP system?

**Assumptions I Adopted:**
- **Database-wide comparison:** Every uploaded or updated invoice is checked against all other invoices currently saved in SQLite (`backend/storage/invoices.db`).
- **Exact duplicate rule:** Flags an `exact_duplicate` when both the normalized vendor name (lowercased, punctuation removed, and company endings like `Ltd`, `Limited`, `Inc`, `LLC`, `Co`, `Services` stripped) and normalized invoice number (uppercased, punctuation/spaces removed) match an existing invoice.
- **Possible duplicate rules:** Flags a `possible_duplicate` under any of these cases:
  1. **Identical file bytes:** Matching `SHA-256` file hash, even if extracted metadata differed or failed.
  2. **Same vendor, date, and total:** Matching normalized vendor name, `invoice_date`, and `grand_total` (within rounding tolerance) when the invoice number is missing or different.
  3. **Fuzzy vendor match:** Similar normalized vendor name (`>= 82%` similarity) paired with either a matching normalized invoice number or matching `invoice_date` and `grand_total`.
  4. **Missing or failed vendor match:** Matching normalized `invoice_number`, `invoice_date`, and `grand_total` (within tolerance) even when vendor information is unavailable or failed OCR on one side.
- **Human decision only:** Duplicate detection never deletes, rejects, or blocks an invoice automatically. It flags the match, lists which fields matched and why, and leaves the final decision to a human reviewer.

## 4. Required Fields & Validation Assumptions (Dates, Totals, and Math)
**Questions for the Council:**
- Are Purchase Order (PO) numbers mandatory for all council invoices above a certain spend limit, or exempt for utility and grant payments?
- Must supplier VAT / Tax Registration numbers be mandatory for tax-registered suppliers?

**Assumptions I Adopted:**
- **Required vs. supporting fields:** Five fields are mandatory for validation to pass: `vendor_name`, `invoice_number`, `invoice_date`, `currency`, and `grand_total`. Missing any of these triggers a validation `error`. Supporting fields (`vendor_address`, `vendor_tax_id`, `due_date`, `po_number`, `subtotal`, and `total_tax`) are extracted when present and raise a `warning` if missing.
- **Date validation assumptions:**
  - `invoice_date` and `due_date` must follow valid `YYYY-MM-DD` format (`error` if unparseable).
  - `due_date` cannot be earlier than `invoice_date` (`error`).
  - An `invoice_date` before the year 2000 or more than 30 days in the future raises a `warning` for human checking.
  - If `invoice_date` is missing, the date sequence check records a `warning` (alongside the `required_fields` `error`).
- **Line-item and subtotal validation assumptions:**
  - Line-item prices are normally net of tax (`quantity * unit_price == line_total` within the rounding tolerance), with a `warning` note if a line total matches `quantity * unit_price * (1 + tax_rate / 100)`.
  - When both line-item totals and `subtotal` are present, the sum of line-item totals must equal `subtotal` within the rounding tolerance (`error` if it disagrees; `warning` if `subtotal` or line totals are missing).
- **Grand-total validation assumptions:**
  - When `grand_total` and `subtotal` are present, `subtotal + (total_tax or 0)` must match `grand_total` within the rounding tolerance (`error` if it disagrees).
  - If `subtotal` is missing but line totals and `grand_total` are present, the sum of line totals plus `(total_tax or 0)` is checked against `grand_total` within tolerance.
  - A missing `grand_total` raises an `error`; having `grand_total` without `subtotal` or line totals raises a `warning`.

## 5. Tax Rules & Rounding Tolerance
**Questions for the Council:**
- Do suppliers issue mixed-rate VAT/GST invoices (for example, 20% standard, 5% reduced, 0% zero-rated, or exempt items on the same bill)?
- Are line-item prices quoted net of tax or tax-inclusive?
- What rounding tolerance (`0.01`, `0.02`, or `0.05`) matches the council's finance audit policy?

**Assumptions I Adopted:**
- **Per-line tax rates:** Each line item stores its own `tax_rate` when present, and when every line item has both `line_total` and `tax_rate`, the validator sums line-level tax (`line_total * tax_rate / 100`) and compares it against `total_tax` (`error` if negative or outside tolerance; `warning` if tax breakdown is incomplete).
- **Configurable rounding tolerance:** Rounding tolerance defaults to **`+/- 0.02`** (`VALIDATION_ROUNDING_TOLERANCE=0.02`).

## 6. Data Retention
**Questions for the Council:**
- Under local government financial rules (often 6–7 years), how long must original invoice files, extracted JSON snapshots, and review audit logs be kept?
- Who is allowed to archive or purge superseded or rejected duplicate documents?

**Assumptions I Adopted:**
- **Full local retention:** All uploaded files (`backend/storage/uploads/`), original extraction snapshots (`extraction_results.raw_extracted_json`), and human audit logs (`human_review_history`) are kept in SQLite and local disk storage. No delete button or delete endpoint is exposed in the UI.

## 7. Access Permissions & Authentication
**Questions for the Council:**
- Which login provider does the council use (such as Microsoft Entra ID / Azure AD SSO, Active Directory, or OIDC)?
- What role separation is needed (for example, Uploader/Clerk vs. Senior Accounts Reviewer vs. Payment Approver vs. Read-Only Auditor)?

**Assumptions I Adopted:**
- **Single-workstation local mode:** For this local version, the app runs as an internal clerk workstation where the reviewer types their name when saving edits or review decisions (defaulting to `Accounts Clerk`). Before deploying on a council network, SSO login and role-based access control (RBAC) would need to be added.

## 8. Security and Privacy
**Questions for the Council:**
- Can invoice text be sent to external AI APIs (such as Groq, OpenAI, or Google Gemini), or do council data-protection / GDPR rules require a UK/EU endpoint or a self-hosted model?
- Do sole-trader supplier invoices contain personal details or bank details that need redaction before any external API call?

**Assumptions I Adopted:**
- **Configurable provider & offline fallback:** The AI provider (`auto`, `groq`, `openai`, `gemini`, `openai_compatible`, or `none`) and custom base URL (`LLM_BASE_URL`) are controlled via `backend/.env`. That lets a team point to an approved endpoint, a local OpenAI-compatible server, or `none` (local rule-based extraction with no external calls). API keys stay server-side in `.env` and are never exposed to the frontend or API responses.
- **Upload safety:** Files are checked for allowed extension, non-empty content, max size (15 MB), magic-byte headers, structural validity (including rejecting encrypted PDFs and out-of-bounds images), and stored under random UUID filenames outside any public static folder. Previews are served only as rendered PNGs through `/api/invoices/{id}/preview`.

## 9. Human Approval Workflow
**Questions for the Council:**
- How many sign-off tiers are required (for example, Clerk check -> Budget Holder sign-off -> Finance Director for high-value invoices)?
- Should invoices with validation warnings (not errors) require a supervisor override?

**Assumptions I Adopted:**
- **Mandatory human review:** Every uploaded invoice starts with `needs_human_review = true`. In the review screen, a clerk can `Save Corrections`, `Mark as Reviewed`, `Mark as Ready for Approval`, or `Flag for Further Review`. Marking an invoice `Ready for Approval` is strictly a status record—it never authorizes or triggers a payment. Failed extractions cannot be marked `Ready for Approval`.

## 10. Integration with Existing Payment Systems
**Questions for the Council:**
- Which ERP or finance ledger does the council use (such as SAP, Oracle, Unit4, Civica, or Microsoft Dynamics)?
- Should "Ready for Approval" invoices export as a CSV/JSON batch, push through a webhook/API, or wait for the ERP to pull them?

**Assumptions I Adopted:**
- **Out of scope for this build:** Payment execution and ERP integration are intentionally excluded. Approved/ready records and their full audit history remain structured in SQLite so an export adapter can be added later.
