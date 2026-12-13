import React from 'react';

interface StatCardProps {
  label: string;
  value: number;
  subtitle: string;
  icon: React.ReactNode;
  tone?: 'default' | 'green' | 'amber' | 'red';
  onClick?: () => void;
}

const ACCENT_MAP = {
  default: 'text-navy-800 bg-navy-50 border-navy-100',
  green: 'text-emerald-700 bg-emerald-50 border-emerald-100',
  amber: 'text-amber-700 bg-amber-50 border-amber-100',
  red: 'text-red-700 bg-red-50 border-red-100',
};

export function StatCard({ label, value, subtitle, icon, tone = 'default', onClick }: StatCardProps) {
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`w-full text-left rounded-lg border border-slate-200 bg-white p-5 ${
        onClick ? 'hover:border-navy-300 cursor-pointer' : ''
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</p>
          <p className="mt-2 text-2xl font-semibold text-slate-900 tabular-nums">{value}</p>
        </div>
        <div className={`p-2.5 rounded-lg border ${ACCENT_MAP[tone]}`}>{icon}</div>
      </div>
      <p className="mt-2 text-xs text-slate-600">{subtitle}</p>
    </Tag>
  );
}
