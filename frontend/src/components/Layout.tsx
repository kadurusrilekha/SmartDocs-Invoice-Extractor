import React, { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Building2,
  Cpu,
  FileClock,
  LayoutDashboard,
  Menu,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react';
import { getSystemStatus } from '../api/client';
import type { SystemStatus } from '../types/invoice';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/upload', label: 'Upload Invoice', icon: Upload },
  { to: '/invoices', label: 'Invoice History', icon: FileClock },
];

export function Layout({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [status, setStatus] = useState<SystemStatus | null>(null);

  useEffect(() => {
    getSystemStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);

  const navContent = (
    <div className="flex flex-col h-full">
      <div className="px-5 py-5 border-b border-slate-200 flex items-center gap-3">
        <div className="h-9 w-9 rounded-lg bg-navy-800 text-white flex items-center justify-center shrink-0">
          <Building2 className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-navy-900 truncate">City Council</p>
          <p className="text-xs text-slate-500 truncate">Accounts Invoice Portal</p>
        </div>
      </div>

      <nav className="flex-1 px-3 py-4 space-y-1">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-md text-sm font-medium transition-colors ${
                isActive
                  ? 'bg-navy-800 text-white'
                  : 'text-slate-700 hover:bg-slate-100 hover:text-navy-900'
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="p-4 border-t border-slate-200 bg-slate-50 space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-700">
          <Cpu className="h-4 w-4 text-navy-800 shrink-0" />
          <span>Extraction Engine</span>
        </div>
        {status ? (
          <div className="text-xs text-slate-600 space-y-1">
            <div className="flex items-center justify-between gap-2">
              <span>AI Invoice Reader:</span>
              <span
                className={`font-medium text-right ${status.ai_configured ? 'text-emerald-700' : 'text-amber-700'}`}
              >
                {status.ai_configured ? status.ai_provider.toUpperCase() : 'Automatic Backup'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Document Text Reader:</span>
              <span className="font-medium text-slate-800 text-right">
                {status.tesseract_available
                  ? 'Standard Text Reader'
                  : status.windows_ocr_fallback_available
                    ? 'Windows Text Recognition'
                    : 'Unavailable'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span>Rounding Tolerance:</span>
              <span className="font-medium tabular-nums">
                &plusmn;{status.validation_rounding_tolerance.toFixed(2)}
              </span>
            </div>
          </div>
        ) : (
          <p className="text-xs text-slate-500">Checking system status...</p>
        )}

        <div className="pt-2 border-t border-slate-200 flex items-center gap-1.5 text-[11px] text-slate-500">
          <ShieldCheck className="h-3.5 w-3.5 text-navy-700 shrink-0" />
          <span>Manual review required before payment</span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-50 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 bg-white border-r border-slate-200 shrink-0">
        <div className="sticky top-0 h-screen">{navContent}</div>
      </aside>

      {/* Mobile Sidebar Overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setMobileOpen(false)} />
          <div className="relative w-64 max-w-xs bg-white h-full border-r border-slate-200 z-50">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              className="absolute top-4 right-3 p-1.5 rounded text-slate-500 hover:bg-slate-100"
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" />
            </button>
            {navContent}
          </div>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="lg:hidden bg-white border-b border-slate-200 px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Building2 className="h-5 w-5 text-navy-800" />
            <span className="text-sm font-semibold text-navy-900">Council Invoice Portal</span>
          </div>
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="p-2 rounded-md border border-slate-200 text-slate-700 hover:bg-slate-50"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
