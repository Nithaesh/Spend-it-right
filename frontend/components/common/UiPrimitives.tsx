"use client";

import React from "react";
import { AlertTriangle, Info } from "lucide-react";

export function SectionCard({
  id,
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  id?: string;
  title?: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section
      id={id}
      className={`rounded-[18px] bg-surface border border-line p-5 sm:p-6 ${className}`}
    >
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
          <div>
            {title && (
              <h2 className="text-[15px] font-semibold leading-tight tracking-[-0.01em] text-ink">
                {title}
              </h2>
            )}
            {subtitle && (
              <p className="text-xs text-ink-3 mt-1 max-w-2xl leading-relaxed">{subtitle}</p>
            )}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function MetricCard({
  label,
  value,
  subtext,
  tooltip,
  pill,
  pillTone = "neutral",
  accent = "default",
}: {
  label: string;
  value: string;
  subtext?: string;
  tooltip?: string;
  pill?: string;
  pillTone?: "ok" | "bad" | "neutral";
  accent?: "default" | "violet" | "success" | "warning" | "danger";
}) {
  const valueColors = {
    default: "text-ink",
    violet: "text-accent",
    success: "text-ok",
    warning: "text-warn",
    danger: "text-bad",
  };
  const pillTones = {
    ok: "bg-ok/10 text-ok",
    bad: "bg-bad/10 text-bad",
    neutral: "bg-surface-2 text-ink-2",
  };

  return (
    <div className="rounded-[18px] bg-surface border border-line p-5 flex flex-col justify-between min-h-[128px]">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-xs text-ink-2 min-w-0 truncate">
          {label}
          {tooltip && (
            <span title={tooltip} className="text-ink-3 hover:text-ink-2 cursor-help">
              <Info className="w-3.5 h-3.5" />
            </span>
          )}
        </span>
        {pill && (
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium tabular-nums whitespace-nowrap shrink-0 ${pillTones[pillTone]}`}
          >
            {pillTone !== "neutral" && (
              <span className="w-1.5 h-1.5 rounded-full bg-current" aria-hidden="true" />
            )}
            {pill}
          </span>
        )}
      </div>
      <div>
        <div
          className={`text-[30px] font-semibold leading-none tracking-[-0.02em] tabular-nums mt-3 ${valueColors[accent]}`}
        >
          {value}
        </div>
        {subtext && (
          <div className="text-[11px] text-ink-3 mt-2.5 tabular-nums leading-relaxed">{subtext}</div>
        )}
      </div>
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-bad/25 bg-bad/5 px-4 py-3 text-sm text-ink flex items-start gap-2.5"
    >
      <AlertTriangle className="w-4 h-4 text-bad shrink-0 mt-0.5" />
      <span>{message}</span>
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-line-strong bg-paper/60 p-10 text-center flex flex-col items-center justify-center">
      <div className="w-11 h-11 rounded-xl bg-surface border border-line flex items-center justify-center mb-3">
        <Icon className="w-5 h-5 text-ink-2" strokeWidth={1.75} />
      </div>
      <h3 className="text-[15px] font-semibold leading-tight text-ink">{title}</h3>
      <p className="text-xs text-ink-2 max-w-md mt-1.5 leading-relaxed">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  onConfirm,
  onCancel,
  loading = false,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
  loading?: boolean;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center px-4">
      <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={onCancel} />
      <div
        role="dialog"
        aria-modal="true"
        className="relative z-10 w-full max-w-md rounded-2xl bg-surface border border-line-strong p-6 shadow-[0_24px_60px_rgba(0,0,0,0.55)] space-y-3"
      >
        <h3 className="text-[18px] font-semibold leading-tight tracking-[-0.01em] text-ink">{title}</h3>
        <p className="text-sm text-ink-2 leading-relaxed">{description}</p>
        <div className="flex items-center justify-end gap-2.5 pt-3">
          <button
            onClick={onCancel}
            disabled={loading}
            className="px-4 py-2 rounded-full border border-line bg-paper hover:bg-surface-2 text-xs font-medium text-ink transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={loading}
            className="px-4 py-2 rounded-full bg-ink text-paper text-xs font-medium hover:bg-accent disabled:opacity-50 transition-colors"
          >
            {loading ? "Confirming…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
