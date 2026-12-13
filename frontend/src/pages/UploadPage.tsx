import React, { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileText,
  Loader2,
  ShieldAlert,
  UploadCloud,
} from 'lucide-react';
import { uploadInvoice } from '../api/client';
import {
  DuplicateBadge,
  ExtractionMethodBadge,
  ProcessingBadge,
  ValidationBadge,
} from '../components/StatusBadge';
import type { InvoiceDetail } from '../types/invoice';
import { formatCurrency, formatFileSize } from '../utils/format';

const ALLOWED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png'];
const MAX_SIZE_BYTES = 15 * 1024 * 1024;

function validateClientFile(file: File): string | null {
  const name = file.name.toLowerCase();
  const ext = name.includes('.') ? `.${name.split('.').pop()}` : '';
  if (!ALLOWED_EXTENSIONS.includes(ext)) {
    return `Unsupported file type '${ext || 'unknown'}'. Please upload a PDF, JPG, JPEG, or PNG invoice.`;
  }
  if (file.size === 0) {
    return 'The selected file is empty (0 bytes).';
  }
  if (file.size > MAX_SIZE_BYTES) {
    return `File size (${formatFileSize(file.size)}) exceeds the 15 MB limit.`;
  }
  return null;
}

export function UploadPage() {
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [autoProcess, setAutoProcess] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<InvoiceDetail | null>(null);

  const handleFileSelection = (file: File | undefined) => {
    setError(null);
    setResult(null);
    setProgress(0);
    if (!file) return;

    const validationError = validateClientFile(file);
    if (validationError) {
      setSelectedFile(null);
      setError(validationError);
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    handleFileSelection(file);
  };

  const handleUploadSubmit = async () => {
    if (!selectedFile) return;
    setUploading(true);
    setError(null);
    setProgress(0);
    try {
      const detail = await uploadInvoice(selectedFile, autoProcess, (pct) => setProgress(pct));
      setResult(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to upload invoice.');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-navy-900">Upload Supplier Invoice</h1>
        <p className="mt-1 text-sm text-slate-600">
          Submit PDF or scanned image invoices (JPG, JPEG, PNG up to 15 MB) to read invoice details, run calculation
          checks, and check for duplicates.
        </p>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 space-y-5">
        <div
          onDragEnter={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={(e) => {
            e.preventDefault();
            setDragActive(false);
          }}
          onDrop={handleDrop}
          onClick={() => !uploading && inputRef.current?.click()}
          className={`rounded-lg border-2 border-dashed p-10 text-center cursor-pointer transition-colors ${
            dragActive
              ? 'border-navy-700 bg-navy-50'
              : 'border-slate-300 bg-slate-50/60 hover:border-navy-500 hover:bg-slate-50'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.jpg,.jpeg,.png"
            className="hidden"
            onChange={(e) => handleFileSelection(e.target.files?.[0])}
          />
          <UploadCloud className="h-10 w-10 text-navy-700 mx-auto mb-3" />
          <p className="text-sm font-semibold text-slate-900">
            Drag and drop an invoice document here, or click to browse
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Accepted formats: PDF, JPG, JPEG, PNG &bull; Maximum file size: 15 MB
          </p>
        </div>

        {selectedFile && (
          <div className="rounded-md border border-slate-200 bg-slate-50 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <FileText className="h-5 w-5 text-navy-800 shrink-0" />
              <div className="min-w-0">
                <p className="text-sm font-medium text-slate-900 truncate">{selectedFile.name}</p>
                <p className="text-xs text-slate-500">
                  {selectedFile.type || 'Document'} &bull; {formatFileSize(selectedFile.size)}
                </p>
              </div>
            </div>
            <button
              type="button"
              disabled={uploading}
              onClick={() => {
                setSelectedFile(null);
                setError(null);
                setResult(null);
                if (inputRef.current) inputRef.current.value = '';
              }}
              className="text-xs font-medium text-slate-600 hover:text-slate-900 self-start sm:self-center"
            >
              Remove
            </button>
          </div>
        )}

        <label className="flex items-center gap-2.5 text-sm text-slate-700 select-none">
          <input
            type="checkbox"
            checked={autoProcess}
            onChange={(e) => setAutoProcess(e.target.checked)}
            disabled={uploading}
            className="h-4 w-4 rounded border-slate-300 text-navy-800 focus:ring-navy-700"
          />
          <span>Automatically read invoice details, check calculations, and check for duplicates after upload</span>
        </label>

        {uploading && (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-slate-700">
              <span className="flex items-center gap-2">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-navy-800" />
                {progress < 100
                  ? `Uploading document (${progress}%)...`
                  : autoProcess
                    ? 'Reading document text, checking calculations, and screening for duplicates...'
                    : 'Saving document securely...'}
              </span>
              <span className="tabular-nums">{progress}%</span>
            </div>
            <div className="w-full bg-slate-200 rounded-full h-2 overflow-hidden">
              <div className="bg-navy-800 h-2 transition-all" style={{ width: `${progress}%` }} />
            </div>
          </div>
        )}

        {error && (
          <div className="rounded-md border border-red-200 bg-red-50 p-4 flex items-start gap-2.5 text-sm text-red-800">
            <AlertCircle className="h-5 w-5 text-red-700 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Upload rejected</p>
              <p className="mt-0.5">{error}</p>
            </div>
          </div>
        )}

        <div className="flex items-center justify-end gap-3 pt-2 border-t border-slate-200">
          <button
            type="button"
            disabled={!selectedFile || uploading}
            onClick={handleUploadSubmit}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-md bg-navy-800 text-white text-sm font-medium hover:bg-navy-900 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {uploading ? 'Processing...' : 'Upload & Process Invoice'}
          </button>
        </div>
      </div>

      {result && (
        <div className="rounded-lg border border-slate-200 bg-white p-6 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="flex items-center gap-2.5">
              {result.processing_status === 'failed' ? (
                <ShieldAlert className="h-5 w-5 text-red-700" />
              ) : (
                <CheckCircle2 className="h-5 w-5 text-emerald-700" />
              )}
              <div>
                <h2 className="text-base font-semibold text-navy-900">
                  Invoice #{result.id} Stored ({result.original_filename})
                </h2>
                <p className="text-xs text-slate-500">
                  {formatFileSize(result.file_size)} &bull; {result.page_count} page(s)
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => navigate(`/invoices/${result.id}`)}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-md bg-navy-800 text-white text-sm font-medium hover:bg-navy-900"
            >
              Inspect &amp; Review Invoice
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <ProcessingBadge status={result.processing_status} />
            <ValidationBadge status={result.validation_status} />
            <DuplicateBadge status={result.duplicate_status} />
            <ExtractionMethodBadge method={result.extraction_method} />
          </div>

          {result.error_message && (
            <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800">
              {result.error_message}
            </div>
          )}

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-2 text-sm">
            <div>
              <p className="text-xs text-slate-500">Vendor</p>
              <p className="font-medium text-slate-900">{result.vendor_name || 'Missing'}</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Invoice Number</p>
              <p className="font-medium text-slate-900 font-mono">{result.invoice_number || 'Missing'}</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Invoice Date</p>
              <p className="font-medium text-slate-900">{result.invoice_date || 'Missing'}</p>
            </div>
            <div>
              <p className="text-xs text-slate-500">Grand Total</p>
              <p className="font-medium text-slate-900 tabular-nums">
                {formatCurrency(result.grand_total, result.currency)}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
