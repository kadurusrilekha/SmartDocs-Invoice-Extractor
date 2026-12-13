import { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Search, Upload, X } from 'lucide-react';
import { listInvoices } from '../api/client';
import { EmptyState, ErrorAlert, LoadingSpinner } from '../components/Feedback';
import {
  DuplicateBadge,
  ExtractionMethodBadge,
  ProcessingBadge,
  ReviewStatusBadge,
  ValidationBadge,
} from '../components/StatusBadge';
import type { InvoiceSummary } from '../types/invoice';
import { formatCurrency, formatDateTime } from '../utils/format';

export function HistoryPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [search, setSearch] = useState(searchParams.get('search') || '');
  const [processingStatus, setProcessingStatus] = useState(searchParams.get('processing_status') || '');
  const [reviewStatus, setReviewStatus] = useState(searchParams.get('review_status') || '');
  const [validationStatus, setValidationStatus] = useState(searchParams.get('validation_status') || '');
  const [duplicateStatus, setDuplicateStatus] = useState(searchParams.get('duplicate_status') || '');

  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadInvoices = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listInvoices({
        search: search || undefined,
        processing_status: processingStatus || undefined,
        review_status: reviewStatus || undefined,
        validation_status: validationStatus || undefined,
        duplicate_status: duplicateStatus || undefined,
      });
      setInvoices(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load invoice history.');
    } finally {
      setLoading(false);
    }
  }, [search, processingStatus, reviewStatus, validationStatus, duplicateStatus]);

  useEffect(() => {
    loadInvoices();
  }, [loadInvoices]);

  const clearFilters = () => {
    setSearch('');
    setProcessingStatus('');
    setReviewStatus('');
    setValidationStatus('');
    setDuplicateStatus('');
    setSearchParams({});
  };

  const hasFilters = Boolean(search || processingStatus || reviewStatus || validationStatus || duplicateStatus);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-navy-900">Invoice History</h1>
          <p className="mt-1 text-sm text-slate-600">
            Search, filter, and review all uploaded supplier invoices and their current statuses.
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate('/upload')}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-navy-800 text-white text-sm font-medium hover:bg-navy-900 self-start"
        >
          <Upload className="h-4 w-4" />
          Upload Invoice
        </button>
      </div>

      {/* Filters Bar */}
      <div className="rounded-lg border border-slate-200 bg-white p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-6 gap-3">
        <div className="lg:col-span-2 relative">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search vendor, invoice #, PO #, filename..."
            className="w-full pl-9 pr-3 py-2 text-sm border border-slate-300 rounded-md focus:outline-none focus:ring-2 focus:ring-navy-700"
          />
        </div>

        <select
          value={processingStatus}
          onChange={(e) => setProcessingStatus(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-300 rounded-md bg-white focus:outline-none focus:ring-2 focus:ring-navy-700"
        >
          <option value="">All Statuses</option>
          <option value="extracted">Processed</option>
          <option value="uploaded">Uploaded</option>
          <option value="failed">Failed</option>
        </select>

        <select
          value={reviewStatus}
          onChange={(e) => setReviewStatus(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-300 rounded-md bg-white focus:outline-none focus:ring-2 focus:ring-navy-700"
        >
          <option value="">All Review States</option>
          <option value="pending_review,flagged">Pending / Flagged Review</option>
          <option value="pending_review">Pending Review</option>
          <option value="flagged">Flagged for Review</option>
          <option value="reviewed">Reviewed</option>
          <option value="ready_for_approval">Reviewed – Awaiting Approval</option>
        </select>

        <select
          value={validationStatus}
          onChange={(e) => setValidationStatus(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-300 rounded-md bg-white focus:outline-none focus:ring-2 focus:ring-navy-700"
        >
          <option value="">All Check Results</option>
          <option value="valid">Passed</option>
          <option value="warning">Warnings</option>
          <option value="error">Errors Found</option>
        </select>

        <div className="flex items-center gap-2">
          <select
            value={duplicateStatus}
            onChange={(e) => setDuplicateStatus(e.target.value)}
            className="w-full px-3 py-2 text-sm border border-slate-300 rounded-md bg-white focus:outline-none focus:ring-2 focus:ring-navy-700"
          >
            <option value="">All Duplicate Checks</option>
            <option value="exact_duplicate,possible_duplicate">All Duplicates (Exact &amp; Possible)</option>
            <option value="exact_duplicate">Exact Duplicate</option>
            <option value="possible_duplicate">Possible Duplicate</option>
            <option value="none">No Duplicate</option>
          </select>
          {hasFilters && (
            <button
              type="button"
              onClick={clearFilters}
              title="Clear filters"
              className="p-2 rounded-md border border-slate-300 text-slate-600 hover:bg-slate-50 shrink-0"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {loading ? (
        <LoadingSpinner label="Loading invoice history..." />
      ) : error ? (
        <ErrorAlert message={error} onRetry={loadInvoices} />
      ) : invoices.length === 0 ? (
        <EmptyState
          title="No matching invoices"
          description={
            hasFilters
              ? 'Try clearing your search or filter criteria to see all invoices.'
              : 'No invoices have been uploaded yet.'
          }
          action={
            hasFilters ? (
              <button
                type="button"
                onClick={clearFilters}
                className="px-4 py-2 rounded-md border border-slate-300 bg-white text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Reset Filters
              </button>
            ) : (
              <button
                type="button"
                onClick={() => navigate('/upload')}
                className="px-4 py-2 rounded-md bg-navy-800 text-white text-sm font-medium hover:bg-navy-900"
              >
                Upload Invoice
              </button>
            )
          }
        />
      ) : (
        <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
          <div className="px-5 py-3 border-b border-slate-200 bg-slate-50 text-xs font-medium text-slate-600">
            Showing {invoices.length} invoice(s)
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-5 py-3">ID / Vendor</th>
                  <th className="px-4 py-3">Invoice #</th>
                  <th className="px-4 py-3">Upload Date</th>
                  <th className="px-4 py-3">Total Amount</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Invoice Checks</th>
                  <th className="px-4 py-3">Duplicate Check</th>
                  <th className="px-5 py-3">Review Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {invoices.map((inv) => (
                  <tr
                    key={inv.id}
                    onClick={() => navigate(`/invoices/${inv.id}`)}
                    className="hover:bg-slate-50 cursor-pointer"
                  >
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono text-slate-400">#{inv.id}</span>
                        <span className="font-medium text-slate-900">
                          {inv.vendor_name || <span className="text-slate-400 italic">Vendor missing</span>}
                        </span>
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5 flex items-center gap-2">
                        <span className="truncate max-w-[200px]">{inv.original_filename}</span>
                        <ExtractionMethodBadge method={inv.extraction_method} />
                      </div>
                    </td>
                    <td className="px-4 py-3.5 font-mono text-xs text-slate-700">
                      {inv.invoice_number || <span className="text-slate-400 italic font-sans">Missing</span>}
                    </td>
                    <td className="px-4 py-3.5 text-xs text-slate-600 whitespace-nowrap">
                      {formatDateTime(inv.created_at)}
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
                    <td className="px-5 py-3.5">
                      <ReviewStatusBadge status={inv.review_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
