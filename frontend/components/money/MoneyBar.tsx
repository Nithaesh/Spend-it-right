"use client";

import React, { useMemo, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { DUR, EASE, SPRING, springOrNone } from "@/lib/motion";
import { formatINR, formatNumber } from "@/lib/format";
import { segmentColor, type MoneySegment } from "@/lib/money";

export type { MoneySegment };

export interface MoneyBarProps {
  budget: number;
  segments: MoneySegment[];
  spent?: number;
  remaining?: number;
  size?: "lg" | "md" | "sm";
  caption?: React.ReactNode;
  meta?: React.ReactNode;
  /** Short note under the bar when nothing is selected. */
  hint?: string;
  emptyLabel?: string;
  showLegend?: boolean;
  showDetail?: boolean;
  /** Change this value when a new plan arrives to clear the pinned segment. */
  resetKey?: string | number;
  className?: string;
}

const HEIGHT: Record<NonNullable<MoneyBarProps["size"]>, string> = {
  lg: "h-14 sm:h-20",
  md: "h-12 sm:h-14",
  sm: "h-9",
};

export function MoneyBar({
  budget,
  segments,
  spent,
  remaining,
  size = "md",
  caption,
  meta,
  hint = "Hover, tap or tab to a segment to see who it pays and what it may return.",
  emptyLabel = "No plan yet",
  showLegend = true,
  showDetail = true,
  resetKey,
  className = "",
}: MoneyBarProps) {
  const reduce = useReducedMotion();
  // Pinned = a slice the visitor tapped. It is tied to the plan it was picked in,
  // so a new plan (new resetKey) starts with nothing pinned, without an effect.
  const [pinned, setPinned] = useState<{
    key: string;
    resetKey: string | number | undefined;
  } | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);

  const safeBudget = budget > 0 ? budget : 0;
  const totalSpent = useMemo(
    () => (spent !== undefined ? spent : segments.reduce((sum, s) => sum + s.amount, 0)),
    [segments, spent]
  );
  const left = Math.max(0, remaining !== undefined ? remaining : safeBudget - totalSpent);
  const unspentPct = safeBudget > 0 ? Math.min(100, (left / safeBudget) * 100) : 0;

  const layout = useMemo(() => {
    if (safeBudget <= 0) return [];
    let cursor = 0;
    return segments.map((seg) => {
      const pct = Math.max(0, Math.min(100, (seg.amount / safeBudget) * 100));
      const start = cursor;
      cursor = Math.min(100, cursor + pct);
      return { seg, start, pct };
    });
  }, [segments, safeBudget]);

  const pinnedKey = pinned && pinned.resetKey === resetKey ? pinned.key : null;
  const hoveredKey = hovered && segments.some((s) => s.key === hovered) ? hovered : null;
  const activeKey = hoveredKey ?? pinnedKey;
  const active = activeKey ? segments.find((s) => s.key === activeKey) ?? null : null;

  const barTransition = springOrNone(reduce, SPRING.bar);
  const quick = reduce ? { duration: 0 } : { duration: DUR.micro, ease: EASE };

  const detail = active ? (
    <span className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 text-sm">
      <span className="font-display text-[15px] font-semibold text-ink">{active.label}</span>
      <span className="text-muted">
        {active.posts} post{active.posts === 1 ? "" : "s"}
      </span>
      <span className="text-ink num font-medium">{formatINR(active.amount)}</span>
      <span className="text-muted num">
        likely {formatNumber(active.low)}–{formatNumber(active.high)} views
      </span>
      {active.risk !== null && active.risk !== undefined && active.risk >= 0.35 && (
        <span className="inline-flex items-center gap-1.5 text-risk text-[13px]">
          <span className="h-1.5 w-1.5 rounded-full bg-risk" aria-hidden="true" />
          {active.risk >= 0.65 ? "High audit risk" : "Check audit first"} ({active.risk.toFixed(2)})
        </span>
      )}
    </span>
  ) : (
    <span className="text-[13px] text-muted-2">{segments.length === 0 ? emptyLabel : hint}</span>
  );

  return (
    <div className={className}>
      {(caption || meta) && (
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <div className="text-[13px] text-muted">{caption}</div>
          <div className="font-display num text-[15px] font-medium text-ink sm:text-lg">{meta}</div>
        </div>
      )}

      <div
        role="group"
        aria-label={`Money bar: ${formatINR(totalSpent)} of ${formatINR(safeBudget)} allocated`}
        className={`relative w-full overflow-hidden rounded-[10px] border border-line bg-panel ${HEIGHT[size]}`}
      >
        {segments.length === 0 ? (
          <div className="hatch flex h-full w-full items-center justify-center px-4 text-center text-[13px] text-muted">
            {emptyLabel}
          </div>
        ) : (
          <div className="absolute inset-0">
            {/* Unspent money stays visible at the right end. */}
            <AnimatePresence initial={false}>
              {left > 0 && safeBudget > 0 && (
                <motion.div
                  key="unspent"
                  className="hatch absolute inset-y-0 right-0 border-l border-line-strong"
                  initial={reduce ? false : { opacity: 0, width: 0 }}
                  animate={{ opacity: 1, width: `${unspentPct}%` }}
                  exit={{ opacity: 0, width: 0 }}
                  transition={barTransition}
                  aria-hidden="true"
                />
              )}
            </AnimatePresence>

            <AnimatePresence initial={false}>
              {layout.map(({ seg, start, pct }) => {
                const isActive = activeKey === seg.key;
                const dimmed = activeKey !== null && !isActive;
                const risky = seg.risk !== null && seg.risk !== undefined && seg.risk >= 0.35;
                return (
                  <motion.button
                    key={seg.key}
                    type="button"
                    aria-label={`${seg.label}: ${seg.posts} post${seg.posts === 1 ? "" : "s"}, ${formatINR(
                      seg.amount
                    )}, likely ${formatNumber(seg.low)} to ${formatNumber(seg.high)} views${
                      risky ? `, audit risk ${(seg.risk ?? 0).toFixed(2)}` : ""
                    }`}
                    aria-pressed={pinnedKey === seg.key}
                    className="group absolute inset-y-0 cursor-pointer border-0 bg-transparent p-0"
                    style={{ left: `${start}%`, width: `${pct}%` }}
                    initial={reduce ? false : { opacity: 0, width: 0 }}
                    animate={{
                      opacity: dimmed ? 0.4 : 1,
                      width: `${pct}%`,
                      left: `${start}%`,
                    }}
                    exit={reduce ? { opacity: 0 } : { opacity: 0, width: 0 }}
                    transition={{
                      width: barTransition,
                      left: barTransition,
                      opacity: quick,
                    }}
                    onPointerEnter={(e) => {
                      if (e.pointerType !== "touch") setHovered(seg.key);
                    }}
                    onPointerLeave={(e) => {
                      if (e.pointerType !== "touch") setHovered((k) => (k === seg.key ? null : k));
                    }}
                    onFocus={() => setHovered(seg.key)}
                    onBlur={() => setHovered((k) => (k === seg.key ? null : k))}
                    onClick={() =>
                      setPinned((p) =>
                        p && p.key === seg.key && p.resetKey === resetKey
                          ? null
                          : { key: seg.key, resetKey }
                      )
                    }
                  >
                    <span
                      className="absolute inset-y-[3px] right-[1px] left-[1px] rounded-[6px] transition-[box-shadow,filter] duration-150"
                      style={{
                        background: segmentColor(seg.key),
                        boxShadow: isActive ? "inset 0 0 0 2px var(--ink)" : undefined,
                        filter: isActive ? "brightness(1.12)" : undefined,
                      }}
                      aria-hidden="true"
                    >
                      {risky && (
                        <span className="absolute inset-x-0 top-0 h-[3px] rounded-t-[6px] bg-risk" />
                      )}
                    </span>
                  </motion.button>
                );
              })}
            </AnimatePresence>
          </div>
        )}
      </div>

      {showDetail && (
        <div
          className="mt-2.5 flex min-h-[24px] flex-wrap items-center justify-between gap-x-6 gap-y-1"
          aria-live="polite"
        >
          {detail}
          {segments.length > 0 && (
            <span className="num text-[12px] text-muted-2">
              {formatINR(totalSpent)} placed · {left > 0 ? `${formatINR(left)} unspent` : "fully spent"}
            </span>
          )}
        </div>
      )}

      {showLegend && segments.length > 0 && (
        <div
          className="mt-2 flex snap-x gap-1.5 overflow-x-auto pb-1"
          role="group"
          aria-label="Creators in this plan"
        >
          {segments.map((seg) => {
            const isActive = activeKey === seg.key;
            const risky = seg.risk !== null && seg.risk !== undefined && seg.risk >= 0.35;
            return (
              <button
                key={seg.key}
                type="button"
                aria-pressed={pinnedKey === seg.key}
                onClick={() =>
                  setPinned((p) =>
                    p && p.key === seg.key && p.resetKey === resetKey
                      ? null
                      : { key: seg.key, resetKey }
                  )
                }
                onPointerEnter={(e) => {
                  if (e.pointerType !== "touch") setHovered(seg.key);
                }}
                onPointerLeave={(e) => {
                  if (e.pointerType !== "touch") setHovered((k) => (k === seg.key ? null : k));
                }}
                onFocus={() => setHovered(seg.key)}
                onBlur={() => setHovered((k) => (k === seg.key ? null : k))}
                className={`press inline-flex min-h-[44px] shrink-0 snap-start items-center gap-2 rounded-full border px-3.5 text-[13px] ${
                  isActive
                    ? "border-line-strong bg-panel-2 text-ink"
                    : "border-line bg-transparent text-muted hover:border-line-strong hover:text-ink"
                }`}
              >
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-[3px]"
                  style={{ background: segmentColor(seg.key) }}
                  aria-hidden="true"
                />
                <span className="whitespace-nowrap">{seg.label}</span>
                <span className="num whitespace-nowrap text-muted-2">{formatINR(seg.amount)}</span>
                {risky && (
                  <span
                    className="h-1.5 w-1.5 shrink-0 rounded-full bg-risk"
                    aria-label="Audit flag"
                  />
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
