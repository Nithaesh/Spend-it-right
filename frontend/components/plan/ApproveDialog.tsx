"use client";

import React, { useEffect, useRef } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { DUR, EASE, SPRING, springOrNone } from "@/lib/motion";

/** Confirm dialog for approving a plan. Closes on Escape or backdrop click. */
export function ApproveDialog({
  open,
  title,
  description,
  confirmLabel,
  loading = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const reduce = useReducedMotion();
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const t = window.setTimeout(() => cancelRef.current?.focus(), 60);
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape" && !loading) onCancel();
    }
    window.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, loading, onCancel]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="approve"
          className="fixed inset-0 z-50 flex items-center justify-center px-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: DUR.micro, ease: EASE }}
        >
          <div className="absolute inset-0 bg-black/65" onClick={loading ? undefined : onCancel} aria-hidden="true" />
          <motion.div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="approve-title"
            aria-describedby="approve-desc"
            initial={reduce ? false : { opacity: 0, y: 14, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, y: 8, scale: 0.98 }}
            transition={springOrNone(reduce, SPRING.pop)}
            className="relative z-10 w-full max-w-[440px] rounded-[16px] border border-line-strong bg-panel p-6 shadow-[0_28px_70px_rgba(0,0,0,0.6)] sm:p-7"
          >
            <h2
              id="approve-title"
              className="font-display text-[22px] leading-tight font-semibold tracking-[-0.02em] text-ink"
            >
              {title}
            </h2>
            <p id="approve-desc" className="body-text mt-2 text-muted">
              {description}
            </p>
            <div className="mt-6 flex flex-wrap items-center justify-end gap-2.5">
              <button
                ref={cancelRef}
                type="button"
                onClick={onCancel}
                disabled={loading}
                className="press inline-flex min-h-[44px] items-center rounded-full border border-line px-5 text-[14px] text-ink hover:border-line-strong disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={onConfirm}
                disabled={loading}
                className="press inline-flex min-h-[44px] items-center rounded-full bg-ink px-5 text-[14px] font-medium text-bg hover:opacity-90 disabled:opacity-50"
              >
                {loading ? "Approving…" : confirmLabel}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
