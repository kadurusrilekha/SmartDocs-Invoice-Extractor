import React from 'react';

type BadgeTone = 'navy' | 'green' | 'amber' | 'red' | 'slate';

const TONE_CLASSES: Record<BadgeTone, string> = {
  navy: 'bg-navy-50 text-navy-800 border-navy-200',
  green: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  amber: 'bg-amber-50 text-amber-800 border-amber-200',
  red: 'bg-red-50 text-red-800 border-red-200',
  slate: 'bg-slate-100 text-slate-700 border-slate-200',
};

export function Badge({ tone = 'slate', children }: { tone?: BadgeTone; children: React.ReactNode }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border whitespace-nowrap ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}

export function ProcessingBadge({ status }: { status: string }) {
  switch (status) {
    case 'extracted':
      return <Badge tone="green">Processed</Badge>;
    case 'processing':
      return <Badge tone="navy">Processing</Badge>;
    case 'failed':
      return <Badge tone="red">Failed</Badge>;
    default:
      return <Badge tone="slate">Uploaded</Badge>;
  }
}

export function ReviewStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'ready_for_approval':
      return <Badge tone="green">Awaiting Approval</Badge>;
    case 'reviewed':
      return <Badge tone="navy">Reviewed</Badge>;
    case 'flagged':
      return <Badge tone="red">Flagged for Review</Badge>;
    default:
      return <Badge tone="amber">Pending Review</Badge>;
  }
}

export function ValidationBadge({ status }: { status: string }) {
  switch (status) {
    case 'valid':
      return <Badge tone="green">Passed</Badge>;
    case 'warning':
      return <Badge tone="amber">Warnings</Badge>;
    case 'error':
      return <Badge tone="red">Errors Found</Badge>;
    default:
      return <Badge tone="slate">Pending</Badge>;
  }
}

export function DuplicateBadge({ status }: { status: string }) {
  switch (status) {
    case 'exact_duplicate':
      return <Badge tone="red">Exact Duplicate</Badge>;
    case 'possible_duplicate':
      return <Badge tone="red">Possible Duplicate</Badge>;
    case 'none':
      return <Badge tone="green">No Duplicate</Badge>;
    default:
      return <Badge tone="slate">Not Checked</Badge>;
  }
}

export function ExtractionMethodBadge({ method }: { method: string | null | undefined }) {
  if (!method) return <Badge tone="slate">Not Processed</Badge>;
  if (method === 'fallback_rule_based') {
    return <Badge tone="amber">Automatic Backup Extraction</Badge>;
  }
  return <Badge tone="navy">AI Invoice Reader ({method.replace('llm_', '').toUpperCase()})</Badge>;
}
