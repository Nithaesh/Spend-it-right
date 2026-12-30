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
      className={`rounded-2xl bg-[#191A22] border border-white/[0.08] p-5 sm:p-6 ${className}`}
    >
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
          <div>
            {title && <h2 className="text-base font-semibold text-[#F3F3F7]">{title}</h2>}
            {subtitle && <p className="text-xs text-[#A1A2B0] mt-0.5">{subtitle}</p>}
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
  accent = "default",
}: {
  label: string;
  value: string;
  subtext?: string;
  tooltip?: string;
  accent?: "default" | "violet" | "success" | "warning" | "danger";
}) {
  const valueColors = {
    default: "text-[#F3F3F7]",
    violet: "text-[#B99AFB]",
    success: "text-[#4BCBA5]",
    warning: "text-[#F1B866]",
    danger: "text-[#F16F7E]",
  };

  return (
    <div className="rounded-2xl bg-[#191A22] border border-white/[0.08] p-4 sm:p-5 flex flex-col justify-between">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-[#A1A2B0]">{label}</span>
        {tooltip && (
          <span title={tooltip} className="text-[#737585] hover:text-[#A1A2B0] cursor-help">
            <Info className="w-3.5 h-3.5" />
          </span>
        )}
      </div>
      <div className={`text-xl sm:text-2xl font-semibold tracking-tight tabular-nums mt-2 ${valueColors[accent]}`}>
        {value}
      </div>
      {subtext && <div className="text-xs text-[#737585] mt-1 tabular-nums">{subtext}</div>}
    </div>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-[#F16F7E]/35 bg-[#F16F7E]/10 px-4 py-3 text-sm text-[#F3F3F7] flex items-start gap-2.5"
    >
      <AlertTriangle className="w-4 h-4 text-[#F16F7E] shrink-0 mt-0.5" />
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
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-dashed border-white/[0.10] bg-[#191A22]/50 p-10 text-center flex flex-col items-center justify-center">
      <div className="w-11 h-11 rounded-xl bg-[#20212B] border border-white/[0.08] flex items-center justify-center mb-3">
        <Icon className="w-5 h-5 text-[#9885FF]" />
      </div>
      <h3 className="text-sm font-semibold text-[#F3F3F7]">{title}</h3>
      <p className="text-xs text-[#A1A2B0] max-w-md mt-1">{description}</p>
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
      <div className="fixed inset-0 bg-black/75 backdrop-blur-xs" onClick={onCancel} />
      <div
        role="dialog"
        aria-modal="true"
        className="relative z-10 w-full max-w-md rounded-2xl bg-[#191A22] border border-white/[0.12] p-6 shadow-2xl space-y-4"
      >
        <h3 className="text-base font-semibold text-[#F3F3F7]">{title}</h3>
        <p className="text-sm text-[#A1A2B0]">{description}</p>
        <div className="flex items-center justify-end gap-2.5 pt-2">
          <button
            onClick={onCancel}
            disabled={loading}
            className="px-4 py-2 rounded-lg bg-[#252631] hover:bg-[#303240] text-xs font-medium text-[#F3F3F7] transition"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={loading}
            className="px-4 py-2 rounded-lg bg-gradient-to-r from-[#9885FF] to-[#829EFF] text-[#090A0E] text-xs font-semibold hover:opacity-90 disabled:opacity-50 transition"
          >
            {loading ? "Confirming…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
