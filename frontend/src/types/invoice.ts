export type ProcessingStatus = 'uploaded' | 'processing' | 'extracted' | 'failed';
export type ReviewStatus = 'pending_review' | 'reviewed' | 'ready_for_approval' | 'flagged';
export type ValidationStatus = 'pending' | 'valid' | 'warning' | 'error';
export type DuplicateStatus = 'unchecked' | 'none' | 'possible_duplicate' | 'exact_duplicate';

export interface LineItem {
  id: number;
  line_index: number;
  description: string | null;
  quantity: number | null;
  unit_price: number | null;
  tax_rate: number | null;
  line_total: number | null;
  source: string;
}

export interface LineItemInput {
  description: string | null;
  quantity: number | null;
  unit_price: number | null;
  tax_rate: number | null;
  line_total: number | null;
}

export interface ExtractionResult {
  id: number;
  document_type: string;
  text_extraction_method: string;
  ocr_used: boolean;
  ocr_quality_score: number | null;
  ocr_warnings: string[];
  raw_text: string | null;
  extraction_method: string;
  ai_provider: string | null;
  ai_model: string | null;
  raw_extracted_json: Record<string, unknown>;
  field_confidences: Record<string, number | null>;
  schema_valid: boolean;
  extraction_notes: string[];
  created_at: string;
}

export interface ValidationCheck {
  rule_id: string;
  name: string;
  status: 'pass' | 'warning' | 'error';
  message: string;
  details?: Record<string, unknown> | null;
}

export interface ValidationResult {
  id: number;
  overall_status: ValidationStatus;
  tolerance_used: number;
  checks: ValidationCheck[];
  error_count: number;
  warning_count: number;
  created_at: string;
}

export interface MatchedInvoiceSummary {
  id: number;
  original_filename: string;
  vendor_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  currency: string | null;
  grand_total: number | null;
  review_status: ReviewStatus;
  created_at: string;
}

export interface DuplicateMatch {
  id: number;
  invoice_id: number;
  matched_invoice_id: number;
  match_type: 'exact_duplicate' | 'possible_duplicate';
  match_reason: string;
  matched_fields: string[];
  confidence_note: string;
  created_at: string;
  matched_invoice: MatchedInvoiceSummary | null;
}

export interface ReviewHistoryEntry {
  id: number;
  action: string;
  reviewer_name: string;
  previous_status: string | null;
  new_status: string | null;
  notes: string | null;
  changes: Array<{
    field: string;
    before: unknown;
    after: unknown;
  }>;
  created_at: string;
}

export interface InvoiceSummary {
  id: number;
  original_filename: string;
  mime_type: string;
  file_size: number;
  page_count: number;
  processing_status: ProcessingStatus;
  review_status: ReviewStatus;
  needs_human_review: boolean;
  review_reasons: string[];
  vendor_name: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string | null;
  po_number: string | null;
  grand_total: number | null;
  is_human_corrected: boolean;
  validation_status: ValidationStatus;
  duplicate_status: DuplicateStatus;
  error_message: string | null;
  extraction_method: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  vendor_address: string | null;
  vendor_tax_id: string | null;
  subtotal: number | null;
  total_tax: number | null;
  file_sha256: string;
  line_items: LineItem[];
  latest_extraction: ExtractionResult | null;
  latest_validation: ValidationResult | null;
  duplicate_matches: DuplicateMatch[];
  review_history: ReviewHistoryEntry[];
}

export interface DashboardStats {
  total_invoices: number;
  successfully_extracted: number;
  pending_human_review: number;
  possible_duplicates: number;
  validation_errors: number;
  ready_for_approval: number;
  recent_invoices: InvoiceSummary[];
}

export interface SystemStatus {
  app_name: string;
  environment: string;
  ai_configured: boolean;
  ai_provider: string;
  ai_model: string | null;
  tesseract_available: boolean;
  windows_ocr_fallback_available: boolean;
  validation_rounding_tolerance: number;
  max_file_size_mb: number;
}
