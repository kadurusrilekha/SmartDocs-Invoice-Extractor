import type {
  DashboardStats,
  DuplicateMatch,
  InvoiceDetail,
  InvoiceSummary,
  LineItemInput,
  ReviewHistoryEntry,
  SystemStatus,
  ValidationResult,
} from '../types/invoice';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data && typeof data.detail === 'string') {
        detail = data.detail;
      }
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function getDashboardStats(): Promise<DashboardStats> {
  const res = await fetch(apiUrl('/api/dashboard'));
  return handleResponse<DashboardStats>(res);
}

export async function getSystemStatus(): Promise<SystemStatus> {
  const res = await fetch(apiUrl('/api/system/status'));
  return handleResponse<SystemStatus>(res);
}

export interface InvoiceListFilters {
  search?: string;
  processing_status?: string;
  review_status?: string;
  validation_status?: string;
  duplicate_status?: string;
}

export async function listInvoices(filters: InvoiceListFilters = {}): Promise<InvoiceSummary[]> {
  const params = new URLSearchParams();
  if (filters.search) params.set('search', filters.search);
  if (filters.processing_status) params.set('processing_status', filters.processing_status);
  if (filters.review_status) params.set('review_status', filters.review_status);
  if (filters.validation_status) params.set('validation_status', filters.validation_status);
  if (filters.duplicate_status) params.set('duplicate_status', filters.duplicate_status);
  const qs = params.toString();
  const res = await fetch(apiUrl(`/api/invoices${qs ? `?${qs}` : ''}`));
  return handleResponse<InvoiceSummary[]>(res);
}

export async function getInvoiceDetail(invoiceId: number): Promise<InvoiceDetail> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}`));
  return handleResponse<InvoiceDetail>(res);
}

export function getInvoicePreviewUrl(invoiceId: number, page = 1): string {
  return apiUrl(`/api/invoices/${invoiceId}/preview?page=${page}`);
}

export function uploadInvoice(
  file: File,
  autoProcess: boolean,
  onProgress?: (percent: number) => void,
): Promise<InvoiceDetail> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', apiUrl(`/api/invoices/upload?auto_process=${autoProcess ? 'true' : 'false'}`));

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        const pct = Math.round((event.loaded / event.total) * 100);
        onProgress(pct);
      }
    };

    xhr.onload = () => {
      try {
        const parsed = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(parsed as InvoiceDetail);
        } else {
          reject(new Error(parsed?.detail || `Upload failed (${xhr.status})`));
        }
      } catch {
        reject(new Error(`Upload failed (${xhr.status})`));
      }
    };

    xhr.onerror = () => reject(new Error('Network error while uploading invoice.'));
    const formData = new FormData();
    formData.append('file', file);
    xhr.send(formData);
  });
}

export async function processInvoice(invoiceId: number): Promise<InvoiceDetail> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}/process`), { method: 'POST' });
  return handleResponse<InvoiceDetail>(res);
}

export interface UpdateInvoicePayload {
  vendor_name?: string | null;
  vendor_address?: string | null;
  vendor_tax_id?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  due_date?: string | null;
  currency?: string | null;
  po_number?: string | null;
  subtotal?: number | null;
  total_tax?: number | null;
  grand_total?: number | null;
  line_items?: LineItemInput[];
  reviewer_name: string;
  notes?: string;
}

export async function updateInvoiceFields(
  invoiceId: number,
  payload: UpdateInvoicePayload,
): Promise<InvoiceDetail> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}`), {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return handleResponse<InvoiceDetail>(res);
}

export async function validateInvoice(invoiceId: number): Promise<ValidationResult> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}/validate`), { method: 'POST' });
  return handleResponse<ValidationResult>(res);
}

export async function detectDuplicates(invoiceId: number): Promise<DuplicateMatch[]> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}/duplicates`), { method: 'POST' });
  return handleResponse<DuplicateMatch[]>(res);
}

export async function updateReviewStatus(
  invoiceId: number,
  action: 'mark_reviewed' | 'mark_ready_for_approval' | 'flag_for_review',
  reviewerName: string,
  notes?: string,
): Promise<InvoiceDetail> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}/review`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      action,
      reviewer_name: reviewerName,
      notes,
    }),
  });
  return handleResponse<InvoiceDetail>(res);
}

export async function getInvoiceHistory(invoiceId: number): Promise<ReviewHistoryEntry[]> {
  const res = await fetch(apiUrl(`/api/invoices/${invoiceId}/history`));
  return handleResponse<ReviewHistoryEntry[]>(res);
}
