import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Copy,
  FileCheck2,
  FileText,
  Info,
  RefreshCw,
  Upload,
} from 'lucide-react';
import { getDashboardStats, getSystemStatus } from '../api/client';
import { EmptyState, ErrorAlert, LoadingSpinner } from '../components/Feedback';
import { StatCard } from '../components/StatCard';
import {
  DuplicateBadge,
  ExtractionMethodBadge,
  ProcessingBadge,
  ReviewStatusBadge,
  ValidationBadge,
} from '../components/StatusBadge';
import type { DashboardStats, SystemStatus } from '../types/invoice';
import { formatCurrency, formatDateTime } from '../utils/format';

export function DashboardPage() {
  const navigate = useNavigate();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dash, sys] = await Promise.all([getDashboardStats(), getSystemStatus()]);
      setStats(dash);
      setSystemStatus(sys);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dashboard data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-navy-900">Accounts Payable Overview</h1>
          <p className="mt-1 text-sm text-slate-600">
            Track uploaded invoices, extracted details, calculation checks, duplicate alerts, and invoices waiting for
            manual review.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={loadData}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md border border-slate-200 bg-white text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => navigate('/upload')}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-navy-800 text-white text-sm font-medium hover:bg-navy-900"
          >
            <Upload className="h-4 w-4" />
            Upload Invoice
          </button>
        </div>
      </div>

      {systemStatus && !systemStatus.ai_configured && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 flex items-start gap-3 text-sm text-amber-900">
          <Info className="h-5 w-5 text-amber-700 shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="font-semibold">Automatic Backup Extraction Active</p>
            <p className="mt-0.5 text-amber-800">
              The system is reading invoices using automatic backup extraction instead of AI. Every invoice requires
              human review before approval, and accuracy scores show as &ldquo;Not Available&rdquo;.
            </p>
            <details className="mt-2 text-xs text-amber-900">
              <summary className="cursor-pointer font-medium hover:underline">Technical Details</summary>
              <div className="mt-2 rounded border border-amber-200 bg-white/80 p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-slate-700">
                <div>
                  <span className="text-slate-500 block">AI Provider</span>
                  <span className="font-mono">{systemStatus.ai_provider}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">AI Model</span>
                  <span className="font-mono">{systemStatus.ai_model || 'none'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">Text Reader</span>
                  <span className="font-mono">
                    {systemStatus.tesseract_available
                      ? 'tesseract_ocr'
                      : systemStatus.windows_ocr_fallback_available
                        ? 'windows_ocr_fallback'
                        : 'unavailable'}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Environment / Max Size</span>
                  <span className="font-mono">
                    {systemStatus.environment} / {systemStatus.max_file_size_mb} MB
                  </span>
                </div>
              </div>
            </details>
          </div>
        </div>
      )}

      {systemStatus && systemStatus.ai_configured && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 flex items-start gap-3 text-sm text-emerald-900">
          <CheckCircle2 className="h-5 w-5 text-emerald-700 shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="font-semibold">AI Invoice Extraction Enabled</p>
            <p className="mt-0.5 text-emerald-800">
              AI automatically reads invoice documents and extracts important details. The system checks calculations,
              identifies possible duplicates, and highlights missing or incorrect information. Every invoice requires
              human review before approval.
            </p>
            <details className="mt-2 text-xs text-emerald-900">
              <summary className="cursor-pointer font-medium hover:underline select-none">Technical Details</summary>
              <div className="mt-2 rounded border border-emerald-200 bg-white/80 p-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-slate-700">
                <div>
                  <span className="text-slate-500 block">AI Provider</span>
                  <span className="font-mono">{systemStatus.ai_provider}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">AI Model</span>
                  <span className="font-mono">{systemStatus.ai_model || 'default'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">OCR Engine</span>
                  <span className="font-mono">
                    {systemStatus.tesseract_available
                      ? 'tesseract_ocr'
                      : systemStatus.windows_ocr_fallback_available
                        ? 'windows_ocr_fallback'
                        : 'unavailable'}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Environment</span>
                  <span className="font-mono">{systemStatus.environment}</span>
                </div>
              </div>
            </details>
          </div>
        </div>
      )}

      {loading ? (
        <LoadingSpinner label="Loading dashboard metrics..." />
      ) : error ? (
        <ErrorAlert message={error} onRetry={loadData} />
      ) : stats ? (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
            <StatCard
              label="Total Invoices"
              value={stats.total_invoices}
              subtitle="All uploaded supplier invoices"
              icon={<FileText className="h-5 w-5" />}
              onClick={() => navigate('/invoices')}
            />
            <StatCard
              label="Invoices Processed"
              value={stats.successfully_extracted}
              subtitle="Details read and checked for formatting"
              icon={<FileCheck2 className="h-5 w-5" />}
              tone="green"
              onClick={() => navigate('/invoices?processing_status=extracted')}
            />
            <StatCard
              label="Pending Review"
              value={stats.pending_human_review}
              subtitle="Waiting for clerk review or flagged"
              icon={<Clock className="h-5 w-5" />}
              tone="amber"
              onClick={() => navigate('/invoices?review_status=pending_review,flagged')}
            />
            <StatCard
              label="Possible Duplicates"
              value={stats.possible_duplicates}
              subtitle="Exact or possible duplicate matches found"
              icon={<Copy className="h-5 w-5" />}
              tone={stats.possible_duplicates > 0 ? 'red' : 'default'}
              onClick={() => navigate('/invoices?duplicate_status=exact_duplicate,possible_duplicate')}
            />
            <StatCard
              label="Invoice Errors"
              value={stats.validation_errors}
              subtitle="Missing required details or calculation mismatches"
              icon={<AlertTriangle className="h-5 w-5" />}
              tone={stats.validation_errors > 0 ? 'red' : 'default'}
              onClick={() => navigate('/invoices?validation_status=error')}
            />
            <StatCard
              label="Reviewed – Awaiting Approval"
              value={stats.ready_for_approval}
              subtitle="Checked by a clerk (final approval pending)"
              icon={<CheckCircle2 className="h-5 w-5" />}
              tone="green"
              onClick={() => navigate('/invoices?review_status=ready_for_approval')}
            />
          </div>

          <section className="rounded-lg border border-slate-200 bg-white overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold text-navy-900">Recent Invoice Activity</h2>
                <p className="text-xs text-slate-500">Latest uploaded and processed supplier invoices</p>
              </div>
              <button
                type="button"
                onClick={() => navigate('/invoices')}
                className="text-sm font-medium text-navy-800 hover:underline"
              >
                View all history &rarr;
              </button>
            </div>

            {stats.recent_invoices.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No invoices uploaded yet"
                  description="Upload a PDF or scanned image invoice to extract invoice details, run calculation checks, and check for duplicates."
                  action={
                    <button
                      type="button"
                      onClick={() => navigate('/upload')}
                      className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-navy-800 text-white text-sm font-medium hover:bg-navy-900"
                    >
                      <Upload className="h-4 w-4" />
                      Upload First Invoice
                    </button>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-sm">
                  <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-5 py-3">Vendor / File</th>
                      <th className="px-4 py-3">Invoice #</th>
                      <th className="px-4 py-3">Total</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Invoice Checks</th>
                      <th className="px-4 py-3">Duplicate Check</th>
                      <th className="px-4 py-3">Review Status</th>
                      <th className="px-5 py-3">Uploaded</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 bg-white">
                    {stats.recent_invoices.map((inv) => (
                      <tr
                        key={inv.id}
                        onClick={() => navigate(`/invoices/${inv.id}`)}
                        className="hover:bg-slate-50 cursor-pointer"
                      >
                        <td className="px-5 py-3.5">
                          <div className="font-medium text-slate-900">
                            {inv.vendor_name || <span className="text-slate-400 italic">Vendor missing</span>}
                          </div>
                          <div className="text-xs text-slate-500 flex items-center gap-2 mt-0.5">
                            <span className="truncate max-w-[200px]">{inv.original_filename}</span>
                            <ExtractionMethodBadge method={inv.extraction_method} />
                          </div>
                        </td>
                        <td className="px-4 py-3.5 font-mono text-xs text-slate-700">
                          {inv.invoice_number || <span className="text-slate-400 italic font-sans">Missing</span>}
                        </td>
                        <td className="px-4 py-3.5 font-medium text-slate-900 tabular-nums">
                          {formatCurrency(inv.grand_total, inv.currency)}
                        </td>
                        <td className="px-4 py-3.5">
                          <ProcessingBadge status={inv.processing_status} />
                        </td>
                        <td className="px-4 py-3.5">
                          <ValidationBadge status={inv.validation_status} />
                        </td>
                        <td className="px-4 py-3.5">
                          <DuplicateBadge status={inv.duplicate_status} />
                        </td>
                        <td className="px-4 py-3.5">
                          <ReviewStatusBadge status={inv.review_status} />
                        </td>
                        <td className="px-5 py-3.5 text-xs text-slate-500 whitespace-nowrap">
                          {formatDateTime(inv.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
