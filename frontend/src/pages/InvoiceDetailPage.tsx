import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Eye,
  FileText,
  Flag,
  History,
  Info,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
  XCircle,
} from 'lucide-react';
import {
  detectDuplicates,
  getInvoiceDetail,
  getInvoicePreviewUrl,
  processInvoice,
  updateInvoiceFields,
  updateReviewStatus,
  validateInvoice,
} from '../api/client';
import { ErrorAlert, LoadingSpinner, SuccessAlert } from '../components/Feedback';
import {
  Badge,
  DuplicateBadge,
  ExtractionMethodBadge,
  ProcessingBadge,
  ReviewStatusBadge,
  ValidationBadge,
} from '../components/StatusBadge';
import type { InvoiceDetail, LineItemInput } from '../types/invoice';
import { formatCurrency, formatDateTime, formatFileSize } from '../utils/format';
import {
  formatCheckMessage,
  formatCheckTitle,
  formatDocumentType,
  formatExtractionMethodLabel,
  formatExtractionNote,
  formatHistoryActionLabel,
  formatHistoryNotes,
  formatOcrWarning,
  formatReviewerLabel,
  formatReviewReason,
  formatTextReaderMethod,
} from '../utils/plainLanguage';

interface FormState {
  vendor_name: string;
  vendor_address: string;
  vendor_tax_id: string;
  invoice_number: string;
  invoice_date: string;
  due_date: string;
  currency: string;
  po_number: string;
  subtotal: string;
  total_tax: string;
  grand_total: string;
  line_items: Array<{
    description: string;
    quantity: string;
    unit_price: string;
    tax_rate: string;
    line_total: string;
  }>;
}

function toStr(val: string | number | null | undefined): string {
  if (val === null || val === undefined) return '';
  return String(val);
}

function toNumOrNull(val: string): number | null {
  const trimmed = val.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

function buildFormState(detail: InvoiceDetail): FormState {
  return {
    vendor_name: toStr(detail.vendor_name),
    vendor_address: toStr(detail.vendor_address),
    vendor_tax_id: toStr(detail.vendor_tax_id),
    invoice_number: toStr(detail.invoice_number),
    invoice_date: toStr(detail.invoice_date),
    due_date: toStr(detail.due_date),
    currency: toStr(detail.currency),
    po_number: toStr(detail.po_number),
    subtotal: toStr(detail.subtotal),
    total_tax: toStr(detail.total_tax),
    grand_total: toStr(detail.grand_total),
    line_items: detail.line_items.map((li) => ({
      description: toStr(li.description),
      quantity: toStr(li.quantity),
      unit_price: toStr(li.unit_price),
      tax_rate: toStr(li.tax_rate),
      line_total: toStr(li.line_total),
    })),
  };
}

function formatConfidence(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) {
    return 'Not Available';
  }
  return `${Math.round(val * 100)}%`;
}

function formatReviewStatusText(status: string): string {
  switch (status) {
    case 'ready_for_approval':
      return 'Reviewed – Awaiting Approval';
    case 'reviewed':
      return 'Reviewed';
    case 'flagged':
      return 'Flagged for Review';
    case 'pending_review':
      return 'Pending Review';
    default:
      return status;
  }
}

export function InvoiceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const invoiceId = Number(id);

  const [detail, setDetail] = useState<InvoiceDetail | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [viewerTab, setViewerTab] = useState<'preview' | 'text'>('preview');
  const [currentPage, setCurrentPage] = useState(1);
  const [reviewerName, setReviewerName] = useState('Accounts Clerk');
  const [reviewNotes, setReviewNotes] = useState('');

  const loadDetail = useCallback(async () => {
    if (!Number.isFinite(invoiceId)) {
      setError('Invalid invoice ID.');
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await getInvoiceDetail(invoiceId);
      setDetail(data);
      setForm(buildFormState(data));
      setCurrentPage(1);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load invoice details.');
    } finally {
      setLoading(false);
    }
  }, [invoiceId]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const updateScalarField = (key: keyof Omit<FormState, 'line_items'>, value: string) => {
    setForm((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const updateLineField = (
    index: number,
    key: keyof FormState['line_items'][number],
    value: string,
  ) => {
    setForm((prev) => {
      if (!prev) return prev;
      const next = [...prev.line_items];
      next[index] = { ...next[index], [key]: value };
      return { ...prev, line_items: next };
    });
  };

  const addLineItem = () => {
    setForm((prev) =>
      prev
        ? {
            ...prev,
            line_items: [
              ...prev.line_items,
              { description: '', quantity: '', unit_price: '', tax_rate: '', line_total: '' },
            ],
          }
        : prev,
    );
  };

  const removeLineItem = (index: number) => {
    setForm((prev) =>
      prev
        ? {
            ...prev,
            line_items: prev.line_items.filter((_, idx) => idx !== index),
          }
        : prev,
    );
  };

  const handleSaveCorrections = async () => {
    if (!form) return;
    setBusyAction('save');
    setError(null);
    setSuccessMsg(null);
    try {
      const lineItemsPayload: LineItemInput[] = form.line_items.map((li) => ({
        description: li.description.trim() || null,
        quantity: toNumOrNull(li.quantity),
        unit_price: toNumOrNull(li.unit_price),
        tax_rate: toNumOrNull(li.tax_rate),
        line_total: toNumOrNull(li.line_total),
      }));

      const updated = await updateInvoiceFields(invoiceId, {
        vendor_name: form.vendor_name.trim() || null,
        vendor_address: form.vendor_address.trim() || null,
        vendor_tax_id: form.vendor_tax_id.trim() || null,
        invoice_number: form.invoice_number.trim() || null,
        invoice_date: form.invoice_date.trim() || null,
        due_date: form.due_date.trim() || null,
        currency: form.currency.trim().toUpperCase() || null,
        po_number: form.po_number.trim() || null,
        subtotal: toNumOrNull(form.subtotal),
        total_tax: toNumOrNull(form.total_tax),
        grand_total: toNumOrNull(form.grand_total),
        line_items: lineItemsPayload,
        reviewer_name: reviewerName.trim() || 'Accounts Clerk',
        notes: reviewNotes.trim() || undefined,
      });
      setDetail(updated);
      setForm(buildFormState(updated));
      setReviewNotes('');
      setSuccessMsg('Corrections saved and invoice checks updated.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save corrections.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleReviewAction = async (
    action: 'mark_reviewed' | 'mark_ready_for_approval' | 'flag_for_review',
  ) => {
    setBusyAction(action);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await updateReviewStatus(
        invoiceId,
        action,
        reviewerName.trim() || 'Accounts Clerk',
        reviewNotes.trim() || undefined,
      );
      setDetail(updated);
      setReviewNotes('');
      const labels = {
        mark_reviewed: 'Invoice marked as reviewed.',
        mark_ready_for_approval: 'Invoice marked as ready for human payment approval.',
        flag_for_review: 'Invoice flagged for further review.',
      };
      setSuccessMsg(labels[action]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update review status.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleReprocess = async () => {
    setBusyAction('reprocess');
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await processInvoice(invoiceId);
      setDetail(updated);
      setForm(buildFormState(updated));
      setSuccessMsg('Invoice re-read from the original document.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to re-read invoice.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunValidation = async () => {
    setBusyAction('validate');
    setError(null);
    setSuccessMsg(null);
    try {
      await validateInvoice(invoiceId);
      await loadDetail();
      setSuccessMsg('Invoice checks re-run.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to run invoice checks.');
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunDuplicates = async () => {
    setBusyAction('duplicates');
    setError(null);
    setSuccessMsg(null);
    try {
      await detectDuplicates(invoiceId);
      await loadDetail();
      setSuccessMsg('Duplicate invoice check completed.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to run duplicate invoice check.');
    } finally {
      setBusyAction(null);
    }
  };

  if (loading) return <LoadingSpinner label="Loading invoice details..." />;
  if (error && !detail) return <ErrorAlert message={error} onRetry={loadDetail} />;
  if (!detail || !form) return null;

  const rawExtracted = (detail.latest_extraction?.raw_extracted_json || {}) as Record<string, unknown>;
  const confidences = detail.latest_extraction?.field_confidences || {};

  const renderFieldMeta = (fieldKey: string, currentVal: string) => {
    const orig = rawExtracted[fieldKey];
    const origStr = orig === null || orig === undefined ? '' : String(orig);
    const modified = detail.is_human_corrected && origStr !== currentVal;
    const confText = formatConfidence(confidences[fieldKey]);

    return (
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
        <span>Accuracy Score: {confText}</span>
        <div className="flex items-center gap-2">
          {!currentVal && <span className="text-amber-700 font-medium">Missing</span>}
          {modified && (
            <span className="text-navy-700 font-medium">
              Originally read: {origStr || 'Empty'}
            </span>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div className="space-y-1">
          <button
            type="button"
            onClick={() => navigate('/invoices')}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-navy-800 hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Invoice History
          </button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold text-navy-900">
              Invoice #{detail.id}: {detail.vendor_name || detail.original_filename}
            </h1>
            {detail.is_human_corrected && <Badge tone="navy">Human Corrected</Badge>}
          </div>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <ProcessingBadge status={detail.processing_status} />
            <ReviewStatusBadge status={detail.review_status} />
            <ValidationBadge status={detail.validation_status} />
            <DuplicateBadge status={detail.duplicate_status} />
            <ExtractionMethodBadge method={detail.extraction_method} />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={handleReprocess}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busyAction === 'reprocess' ? 'animate-spin' : ''}`} />
            Re-read Document
          </button>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={handleRunValidation}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Re-run Checks
          </button>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={handleRunDuplicates}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <Copy className="h-3.5 w-3.5" />
            Check for Duplicates
          </button>
        </div>
      </div>

      {error && <ErrorAlert message={error} />}
      {successMsg && <SuccessAlert message={successMsg} />}

      {/* Review Reasons & Human Responsibility Banner */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 space-y-2">
        <div className="flex items-start gap-2.5 text-sm">
          <Info className="h-4 w-4 text-navy-800 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold text-navy-900">
              Manual Review Required &amp; Payment Governance
            </p>
            <p className="text-xs text-slate-600">
              Automatic invoice reading and calculation checks assist accounts clerks but never approve or execute
              payments. Final payment approval remains strictly a human responsibility.
            </p>
            {detail.review_reasons.length > 0 && (
              <ul className="mt-1.5 list-disc list-inside text-xs text-slate-700 space-y-0.5">
                {detail.review_reasons.map((reason, idx) => (
                  <li key={idx}>{formatReviewReason(reason)}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Left: Original Document & Raw OCR Text */}
        <div className="xl:col-span-5 rounded-lg border border-slate-200 bg-white overflow-hidden xl:sticky xl:top-6">
          <div className="px-4 py-3 border-b border-slate-200 bg-slate-50 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setViewerTab('preview')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium ${
                  viewerTab === 'preview'
                    ? 'bg-navy-800 text-white'
                    : 'text-slate-700 hover:bg-slate-200/70'
                }`}
              >
                <Eye className="h-3.5 w-3.5" />
                Original Document
              </button>
              <button
                type="button"
                onClick={() => setViewerTab('text')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium ${
                  viewerTab === 'text'
                    ? 'bg-navy-800 text-white'
                    : 'text-slate-700 hover:bg-slate-200/70'
                }`}
              >
                <FileText className="h-3.5 w-3.5" />
                Document Text
              </button>
            </div>
            <span className="text-[11px] text-slate-500 truncate max-w-[160px]" title={detail.original_filename}>
              {formatFileSize(detail.file_size)}
            </span>
          </div>

          {viewerTab === 'preview' ? (
            <div className="p-4 space-y-3">
              {detail.page_count > 1 && (
                <div className="flex items-center justify-between text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded px-3 py-1.5">
                  <button
                    type="button"
                    disabled={currentPage <= 1}
                    onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                    className="inline-flex items-center gap-1 font-medium disabled:opacity-40"
                  >
                    <ChevronLeft className="h-4 w-4" /> Prev
                  </button>
                  <span>
                    Page {currentPage} of {detail.page_count}
                  </span>
                  <button
                    type="button"
                    disabled={currentPage >= detail.page_count}
                    onClick={() => setCurrentPage((p) => Math.min(detail.page_count, p + 1))}
                    className="inline-flex items-center gap-1 font-medium disabled:opacity-40"
                  >
                    Next <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              )}
              <div className="border border-slate-200 rounded bg-slate-100 overflow-auto max-h-[760px] flex justify-center p-2">
                <img
                  src={getInvoicePreviewUrl(detail.id, currentPage)}
                  alt={`Invoice preview page ${currentPage}`}
                  className="max-w-full h-auto rounded shadow-sm bg-white"
                />
              </div>
              <div className="text-[11px] text-slate-500 flex flex-wrap justify-between gap-2 pt-1">
                <span>File: {detail.original_filename}</span>
                <span>{detail.page_count} page(s)</span>
              </div>
            </div>
          ) : (
            <div className="p-4 space-y-3">
              {detail.latest_extraction ? (
                <>
                  <div className="grid grid-cols-2 gap-2 text-xs bg-slate-50 border border-slate-200 rounded p-3">
                    <div>
                      <span className="text-slate-500">File Format:</span>{' '}
                      <span className="font-medium text-slate-900">
                        {formatDocumentType(detail.latest_extraction.document_type)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500">Text Reader:</span>{' '}
                      <span className="font-medium text-slate-900">
                        {formatTextReaderMethod(detail.latest_extraction.text_extraction_method)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500">Scanned Text Reading:</span>{' '}
                      <span className="font-medium text-slate-900">
                        {detail.latest_extraction.ocr_used ? 'Yes' : 'No (Digital PDF)'}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500">Text Reading Quality:</span>{' '}
                      <span className="font-medium text-slate-900">
                        {detail.latest_extraction.ocr_quality_score !== null
                          ? `${detail.latest_extraction.ocr_quality_score.toFixed(1)}%`
                          : 'Not Available'}
                      </span>
                    </div>
                  </div>
                  {detail.latest_extraction.ocr_warnings.length > 0 && (
                    <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 space-y-1">
                      <p className="font-semibold">Document Reading Notes</p>
                      {detail.latest_extraction.ocr_warnings.map((w, i) => (
                        <p key={i}>&bull; {formatOcrWarning(w)}</p>
                      ))}
                    </div>
                  )}
                  <pre className="text-xs font-mono text-slate-800 bg-slate-50 border border-slate-200 rounded p-3 max-h-[600px] overflow-auto whitespace-pre-wrap">
                    {detail.latest_extraction.raw_text || '(No readable text found)'}
                  </pre>
                </>
              ) : (
                <p className="text-sm text-slate-500">No document text has been read yet.</p>
              )}
            </div>
          )}
        </div>

        {/* Right: Duplicate Alerts, Validation, Editable Extracted Fields, Review Controls, History */}
        <div className="xl:col-span-7 space-y-6">
          {/* Extraction Mode Notice */}
          {detail.latest_extraction && (
            <div
              className={`rounded-lg border p-4 text-xs space-y-1 ${
                detail.latest_extraction.extraction_method === 'fallback_rule_based'
                  ? 'border-amber-200 bg-amber-50 text-amber-900'
                  : 'border-navy-200 bg-navy-50 text-navy-900'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 font-semibold">
                <span>
                  How Information Was Extracted:{' '}
                  {formatExtractionMethodLabel(
                    detail.latest_extraction.extraction_method,
                    detail.latest_extraction.ai_provider,
                  )}
                </span>
                <span>
                  Information Format Check: {detail.latest_extraction.schema_valid ? 'Passed' : 'Failed'}
                </span>
              </div>
              {detail.latest_extraction.extraction_notes
                .map(formatExtractionNote)
                .filter((note): note is string => Boolean(note))
                .map((note, idx) => (
                  <p key={idx}>&bull; {note}</p>
                ))}
            </div>
          )}

          {/* Duplicate Detection Panel */}
          <section className="rounded-lg border border-slate-200 bg-white overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Copy className="h-4 w-4 text-navy-800" />
                <h2 className="text-sm font-semibold text-navy-900">Duplicate Invoice Check</h2>
              </div>
              <DuplicateBadge status={detail.duplicate_status} />
            </div>
            <div className="p-5">
              {detail.duplicate_matches.length === 0 ? (
                <div className="flex items-center gap-2 text-sm text-emerald-800">
                  <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
                  <span>No duplicate or matching invoices were found in the system.</span>
                </div>
              ) : (
                <div className="space-y-3">
                  {detail.duplicate_matches.map((match) => (
                    <div
                      key={match.id}
                      className="rounded-md border border-red-200 bg-red-50 p-4 text-sm text-red-900 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold">
                          {match.match_type === 'exact_duplicate'
                            ? 'Exact Duplicate Found'
                            : 'Possible Duplicate Found'}
                        </span>
                        <button
                          type="button"
                          onClick={() => navigate(`/invoices/${match.matched_invoice_id}`)}
                          className="px-2.5 py-1 rounded border border-red-300 bg-white text-xs font-medium text-red-800 hover:bg-red-100"
                        >
                          Open Matching Invoice #{match.matched_invoice_id} &rarr;
                        </button>
                      </div>
                      <p className="text-xs text-red-800">{match.match_reason}</p>
                      {match.matched_invoice && (
                        <div className="rounded border border-red-200 bg-white p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs text-slate-700">
                          <div>
                            <span className="text-slate-400 block">Matched Vendor</span>
                            <span className="font-medium">{match.matched_invoice.vendor_name || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Matched Invoice #</span>
                            <span className="font-mono font-medium">
                              {match.matched_invoice.invoice_number || 'Missing'}
                            </span>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Matched Date</span>
                            <span className="font-medium">{match.matched_invoice.invoice_date || 'Missing'}</span>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Matched Total</span>
                            <span className="font-medium tabular-nums">
                              {formatCurrency(match.matched_invoice.grand_total, match.matched_invoice.currency)}
                            </span>
                          </div>
                        </div>
                      )}
                      <p className="text-[11px] text-red-700 italic">
                        Manual review required. Please compare both invoices before approving or rejecting.
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* Validation Panel */}
          <section className="rounded-lg border border-slate-200 bg-white overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-navy-800" />
                <h2 className="text-sm font-semibold text-navy-900">Invoice Checks</h2>
              </div>
              <div className="flex items-center gap-2">
                {detail.latest_validation && (
                  <span className="text-xs text-slate-500 tabular-nums">
                    Rounding Tolerance: +/-{detail.latest_validation.tolerance_used.toFixed(2)}
                  </span>
                )}
                <ValidationBadge status={detail.validation_status} />
              </div>
            </div>
            <div className="divide-y divide-slate-200">
              {detail.latest_validation?.checks.map((chk) => (
                <div key={chk.rule_id} className="px-5 py-3 flex items-start gap-3 text-sm">
                  {chk.status === 'pass' ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                  ) : chk.status === 'warning' ? (
                    <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
                  ) : (
                    <XCircle className="h-4 w-4 text-red-600 shrink-0 mt-0.5" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-slate-900">{formatCheckTitle(chk.rule_id, chk.name)}</p>
                    <p className="text-xs text-slate-600 mt-0.5">{formatCheckMessage(chk.message)}</p>
                  </div>
                </div>
              )) || <div className="p-5 text-sm text-slate-500">Invoice checks have not been run yet.</div>}
            </div>
          </section>

          {/* Editable Extracted Fields & Line Items */}
          <section className="rounded-lg border border-slate-200 bg-white overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-navy-900">Extracted Invoice Details &amp; Corrections</h2>
              <span className="text-xs text-slate-500">Edit any field if details were missed or misread</span>
            </div>

            <div className="p-5 space-y-5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Vendor Name *</label>
                  <input
                    type="text"
                    value={form.vendor_name}
                    onChange={(e) => updateScalarField('vendor_name', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('vendor_name', form.vendor_name)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Vendor Tax ID / VAT</label>
                  <input
                    type="text"
                    value={form.vendor_tax_id}
                    onChange={(e) => updateScalarField('vendor_tax_id', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('vendor_tax_id', form.vendor_tax_id)}
                </div>

                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Vendor Address</label>
                  <input
                    type="text"
                    value={form.vendor_address}
                    onChange={(e) => updateScalarField('vendor_address', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('vendor_address', form.vendor_address)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Invoice Number *</label>
                  <input
                    type="text"
                    value={form.invoice_number}
                    onChange={(e) => updateScalarField('invoice_number', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm font-mono border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('invoice_number', form.invoice_number)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Purchase Order Number</label>
                  <input
                    type="text"
                    value={form.po_number}
                    onChange={(e) => updateScalarField('po_number', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm font-mono border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('po_number', form.po_number)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Invoice Date *
                  </label>
                  <input
                    type="text"
                    value={form.invoice_date}
                    onChange={(e) => updateScalarField('invoice_date', e.target.value)}
                    placeholder="YYYY-MM-DD"
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('invoice_date', form.invoice_date)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Due Date
                  </label>
                  <input
                    type="text"
                    value={form.due_date}
                    onChange={(e) => updateScalarField('due_date', e.target.value)}
                    placeholder="YYYY-MM-DD"
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('due_date', form.due_date)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Currency *</label>
                  <input
                    type="text"
                    value={form.currency}
                    onChange={(e) => updateScalarField('currency', e.target.value.toUpperCase())}
                    placeholder="e.g. GBP or INR"
                    className="w-full px-3 py-2 text-sm uppercase border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('currency', form.currency)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Subtotal</label>
                  <input
                    type="number"
                    step="0.01"
                    value={form.subtotal}
                    onChange={(e) => updateScalarField('subtotal', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm tabular-nums border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('subtotal', form.subtotal)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Total Tax</label>
                  <input
                    type="number"
                    step="0.01"
                    value={form.total_tax}
                    onChange={(e) => updateScalarField('total_tax', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm tabular-nums border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('total_tax', form.total_tax)}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Grand Total *</label>
                  <input
                    type="number"
                    step="0.01"
                    value={form.grand_total}
                    onChange={(e) => updateScalarField('grand_total', e.target.value)}
                    placeholder="Missing"
                    className="w-full px-3 py-2 text-sm font-semibold tabular-nums border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
                  />
                  {renderFieldMeta('grand_total', form.grand_total)}
                </div>
              </div>

              {/* Line Items Table */}
              <div className="pt-2 space-y-2.5">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Line Items ({form.line_items.length})
                  </h3>
                  <button
                    type="button"
                    onClick={addLineItem}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Plus className="h-3.5 w-3.5" /> Add Line Item
                  </button>
                </div>

                <div className="overflow-x-auto border border-slate-200 rounded-md">
                  <table className="min-w-full divide-y divide-slate-200 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                      <tr>
                        <th className="px-3 py-2">Description</th>
                        <th className="px-2 py-2 w-20">Qty</th>
                        <th className="px-2 py-2 w-24">Unit Price</th>
                        <th className="px-2 py-2 w-20">Tax %</th>
                        <th className="px-2 py-2 w-24">Line Total</th>
                        <th className="px-2 py-2 w-10" />
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-200 bg-white">
                      {form.line_items.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="px-3 py-4 text-center text-slate-500">
                            No line items found. Click &ldquo;Add Line Item&rdquo; to enter them manually.
                          </td>
                        </tr>
                      ) : (
                        form.line_items.map((item, idx) => (
                          <tr key={idx}>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                value={item.description}
                                onChange={(e) => updateLineField(idx, 'description', e.target.value)}
                                placeholder="Description"
                                className="w-full px-2 py-1 border border-slate-300 rounded text-xs"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="number"
                                step="any"
                                value={item.quantity}
                                onChange={(e) => updateLineField(idx, 'quantity', e.target.value)}
                                className="w-full px-2 py-1 border border-slate-300 rounded text-xs tabular-nums"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="number"
                                step="0.01"
                                value={item.unit_price}
                                onChange={(e) => updateLineField(idx, 'unit_price', e.target.value)}
                                className="w-full px-2 py-1 border border-slate-300 rounded text-xs tabular-nums"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="number"
                                step="0.01"
                                value={item.tax_rate}
                                onChange={(e) => updateLineField(idx, 'tax_rate', e.target.value)}
                                className="w-full px-2 py-1 border border-slate-300 rounded text-xs tabular-nums"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="number"
                                step="0.01"
                                value={item.line_total}
                                onChange={(e) => updateLineField(idx, 'line_total', e.target.value)}
                                className="w-full px-2 py-1 border border-slate-300 rounded text-xs tabular-nums font-medium"
                              />
                            </td>
                            <td className="px-2 py-2 text-center">
                              <button
                                type="button"
                                onClick={() => removeLineItem(idx)}
                                title="Remove line item"
                                className="p-1 text-slate-400 hover:text-red-700"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Human Review & Correction Controls */}
              <div className="pt-4 border-t border-slate-200 space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Reviewer Name</label>
                    <input
                      type="text"
                      value={reviewerName}
                      onChange={(e) => setReviewerName(e.target.value)}
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Review / Audit Notes
                    </label>
                    <input
                      type="text"
                      value={reviewNotes}
                      onChange={(e) => setReviewNotes(e.target.value)}
                      placeholder="Optional explanation of corrections or review decision..."
                      className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={handleSaveCorrections}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-navy-800 text-white text-xs font-medium hover:bg-navy-900 disabled:opacity-50"
                  >
                    <Save className="h-3.5 w-3.5" />
                    {busyAction === 'save' ? 'Saving...' : 'Save Corrections'}
                  </button>

                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => handleReviewAction('mark_reviewed')}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-navy-300 bg-navy-50 text-navy-900 text-xs font-medium hover:bg-navy-100 disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Mark as Reviewed
                  </button>

                  <button
                    type="button"
                    disabled={busyAction !== null || detail.processing_status === 'failed'}
                    onClick={() => handleReviewAction('mark_ready_for_approval')}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-emerald-300 bg-emerald-50 text-emerald-900 text-xs font-medium hover:bg-emerald-100 disabled:opacity-50"
                  >
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Mark as Ready for Approval
                  </button>

                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() => handleReviewAction('flag_for_review')}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md border border-red-300 bg-red-50 text-red-900 text-xs font-medium hover:bg-red-100 disabled:opacity-50"
                  >
                    <Flag className="h-3.5 w-3.5" />
                    Flag for Further Review
                  </button>
                </div>
              </div>
            </div>
          </section>

          {/* Human Review History Audit Log */}
          <section className="rounded-lg border border-slate-200 bg-white overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 bg-slate-50 flex items-center gap-2">
              <History className="h-4 w-4 text-navy-800" />
              <h2 className="text-sm font-semibold text-navy-900">Review &amp; Correction History</h2>
            </div>
            <div className="divide-y divide-slate-200">
              {detail.review_history.length === 0 ? (
                <div className="p-5 text-sm text-slate-500">No review activity recorded yet.</div>
              ) : (
                detail.review_history.map((entry) => {
                  const plainNotes = formatHistoryNotes(entry.action, entry.notes);
                  return (
                    <div key={entry.id} className="px-5 py-3.5 text-xs space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-900">
                            {formatReviewerLabel(entry.reviewer_name)}
                          </span>
                          <Badge tone="slate">{formatHistoryActionLabel(entry.action)}</Badge>
                          {entry.previous_status && entry.new_status && entry.previous_status !== entry.new_status && (
                            <span className="text-slate-500">
                              {formatReviewStatusText(entry.previous_status)} &rarr;{' '}
                              {formatReviewStatusText(entry.new_status)}
                            </span>
                          )}
                        </div>
                        <span className="text-slate-400">{formatDateTime(entry.created_at)}</span>
                      </div>
                      {plainNotes && <p className="text-slate-700">{plainNotes}</p>}
                      {entry.changes && entry.changes.length > 0 && (
                        <div className="rounded border border-slate-200 bg-slate-50 p-2.5 space-y-1 font-mono text-[11px]">
                          {entry.changes.map((chg, idx) => (
                            <div key={idx} className="text-slate-700">
                              <span className="font-semibold">{chg.field}:</span>{' '}
                              <span className="text-red-700 line-through">
                                {typeof chg.before === 'object' ? JSON.stringify(chg.before) : String(chg.before ?? 'Empty')}
                              </span>{' '}
                              &rarr;{' '}
                              <span className="text-emerald-700">
                                {typeof chg.after === 'object' ? JSON.stringify(chg.after) : String(chg.after ?? 'Empty')}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </section>

          {/* Expandable Technical Details for Developers & Reviewers */}
          <details className="rounded-lg border border-slate-200 bg-white overflow-hidden">
            <summary className="px-5 py-3.5 bg-slate-50 text-xs font-semibold text-slate-700 cursor-pointer hover:bg-slate-100 select-none">
              Technical Details (For Developers &amp; Reviewers)
            </summary>
            <div className="p-5 space-y-4 text-xs text-slate-700 border-t border-slate-200">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <span className="text-slate-500 block">Extraction Method</span>
                  <span className="font-mono">{detail.latest_extraction?.extraction_method || 'none'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">AI Provider / Model</span>
                  <span className="font-mono">
                    {detail.latest_extraction?.ai_provider || 'none'} / {detail.latest_extraction?.ai_model || 'none'}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Document Type / Text Method</span>
                  <span className="font-mono">
                    {detail.latest_extraction?.document_type || 'n/a'} /{' '}
                    {detail.latest_extraction?.text_extraction_method || 'n/a'}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Schema Valid / OCR Used</span>
                  <span className="font-mono">
                    {String(detail.latest_extraction?.schema_valid ?? 'n/a')} /{' '}
                    {String(detail.latest_extraction?.ocr_used ?? 'n/a')}
                  </span>
                </div>
                <div className="sm:col-span-2">
                  <span className="text-slate-500 block">File SHA-256</span>
                  <span className="font-mono break-all">{detail.file_sha256}</span>
                </div>
              </div>

              {detail.latest_extraction?.extraction_notes && detail.latest_extraction.extraction_notes.length > 0 && (
                <div>
                  <p className="font-semibold text-slate-800 mb-1">Raw Extraction Notes</p>
                  <ul className="list-disc list-inside space-y-0.5 font-mono text-[11px] text-slate-600">
                    {detail.latest_extraction.extraction_notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                </div>
              )}

              {detail.latest_extraction?.ocr_warnings && detail.latest_extraction.ocr_warnings.length > 0 && (
                <div>
                  <p className="font-semibold text-slate-800 mb-1">Raw OCR Warnings</p>
                  <ul className="list-disc list-inside space-y-0.5 font-mono text-[11px] text-slate-600">
                    {detail.latest_extraction.ocr_warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}

              {detail.latest_extraction?.raw_extracted_json && (
                <div>
                  <p className="font-semibold text-slate-800 mb-1">Raw Extracted JSON</p>
                  <pre className="rounded border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] overflow-auto max-h-64">
                    {JSON.stringify(detail.latest_extraction.raw_extracted_json, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          </details>
        </div>
      </div>
    </div>
  );
}
