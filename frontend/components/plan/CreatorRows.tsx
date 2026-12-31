"use client";

import { useMemo, useState } from "react";
import { AnimatePresence, LayoutGroup, motion, useReducedMotion } from "motion/react";
import { ChevronDown } from "lucide-react";
import { formatCompact, formatINR, formatNumber, riskBand } from "@/lib/format";
import { segmentColor } from "@/lib/money";
import { SPRING, springOrNone } from "@/lib/motion";
import { explainPicked, sentenceCase } from "@/lib/planText";
import type { PlanCreator } from "@/types/campaign";

type SortKey = "amount" | "expected" | "risk";

const SORTS: Array<{ key: SortKey; label: string }> = [
  { key: "amount", label: "Cost" },
  { key: "expected", label: "Likely views" },
  { key: "risk", label: "Audit risk" },
];

const RISK_TEXT: Record<string, string> = {
  ok: "text-ok",
  risk: "text-risk",
  excluded: "text-excluded",
  neutral: "text-muted-2",
};

/**
 * The parent gives this component a new React key for every new plan, so open rows
 * and the sort choice reset without an effect.
 */
export function CreatorRows({ creators }: { creators: PlanCreator[] }) {
  const reduce = useReducedMotion();
  const [sortKey, setSortKey] = useState<SortKey>("amount");
  const [open, setOpen] = useState<Record<string, boolean>>({});

  const sorted = useMemo(() => {
    const list = [...creators];
    if (sortKey === "amount") list.sort((a, b) => b.amount - a.amount);
    if (sortKey === "expected") list.sort((a, b) => b.expected - a.expected);
    if (sortKey === "risk") {
      list.sort((a, b) => (b.audit_risk ?? -1) - (a.audit_risk ?? -1));
    }
    return list;
  }, [creators, sortKey]);

  return (
    <div>
      {/* Sort controls sit on their own row, so the column header can share the row grid. */}
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3">
        <span className="text-[13px] text-muted-2">
          {sorted.length} creator{sorted.length === 1 ? "" : "s"}
        </span>
        <div
          className="flex items-center gap-1.5"
          role="group"
          aria-label="Sort backed creators"
        >
          <span className="mr-1 hidden text-[13px] text-muted-2 sm:inline">Sort by</span>
          {SORTS.map((s) => {
            const active = sortKey === s.key;
            return (
              <button
                key={s.key}
                type="button"
                aria-pressed={active}
                onClick={() => setSortKey(s.key)}
                className={`press inline-flex min-h-[40px] items-center rounded-full border px-3.5 text-[13px] transition-colors ${
                  active
                    ? "border-accent bg-accent-soft text-ink"
                    : "border-line text-muted hover:border-line-strong hover:text-ink"
                }`}
              >
                {s.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Column header: same 12-column grid and spans as each row below. */}
      <div
        aria-hidden="true"
        className="hidden grid-cols-12 gap-x-4 border-t border-line py-2.5 text-[12px] text-muted-2 sm:grid"
      >
        <span className="col-span-5">Creator</span>
        <span className="col-span-2">Posts</span>
        <span className="col-span-2">Cost</span>
        <span className="col-span-2">Likely views</span>
        <span className="col-span-1 pr-6 text-right">Audit</span>
      </div>

      <LayoutGroup>
        <ul className="border-t border-line">
          <AnimatePresence initial={false}>
            {sorted.map((c) => {
              const isOpen = !!open[c.creator_id];
              const band = riskBand(c.audit_risk);
              const facts = explainPicked(c);
              const name = c.display_name || c.creator_id.slice(0, 8).toUpperCase();
              return (
                <motion.li
                  key={c.creator_id}
                  layout
                  initial={reduce ? false : { opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={reduce ? { opacity: 0 } : { opacity: 0, y: -6 }}
                  transition={springOrNone(reduce, SPRING.soft)}
                  className="border-b border-line"
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() =>
                      setOpen((prev) => ({ ...prev, [c.creator_id]: !prev[c.creator_id] }))
                    }
                    className="grid min-h-[64px] w-full grid-cols-12 items-center gap-x-4 gap-y-1.5 rounded-[6px] py-4 text-left"
                  >
                    <span className="col-span-12 flex min-w-0 items-center gap-3 sm:col-span-5">
                      <span
                        className="h-3 w-3 shrink-0 rounded-[3px]"
                        style={{ background: segmentColor(c.creator_id) }}
                        aria-hidden="true"
                      />
                      <span className="min-w-0">
                        <span className="font-display block truncate text-[17px] leading-tight font-semibold tracking-[-0.01em] text-ink">
                          {name}
                        </span>
                        <span className="block truncate text-[13px] text-muted-2">
                          {c.niche || "Creator"} · {formatCompact(c.followers)} followers ·{" "}
                          {formatINR(c.price_per_post)} per post
                        </span>
                      </span>
                    </span>

                    <span className="num col-span-4 text-[14px] text-ink sm:col-span-2">
                      <span className="mr-1 text-[12px] text-muted-2 sm:hidden">Posts</span>
                      {c.posts}
                    </span>
                    <span className="num col-span-4 text-[14px] text-ink sm:col-span-2">
                      <span className="mr-1 text-[12px] text-muted-2 sm:hidden">Cost</span>
                      {formatINR(c.amount)}
                    </span>
                    <span className="num col-span-4 text-[14px] text-ink sm:col-span-2">
                      <span className="mr-1 text-[12px] text-muted-2 sm:hidden">Likely</span>
                      {formatNumber(c.expected)}
                    </span>
                    <span className="col-span-12 flex items-center justify-between gap-2 sm:col-span-1 sm:justify-end">
                      <span
                        className={`inline-flex items-center gap-1.5 text-[12px] whitespace-nowrap ${
                          RISK_TEXT[band.tone] ?? "text-muted-2"
                        }`}
                      >
                        <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
                        <span className="sm:hidden">{band.label}</span>
                        {band.value}
                      </span>
                      <ChevronDown
                        className={`h-4 w-4 shrink-0 text-muted-2 transition-transform duration-200 ${
                          isOpen ? "rotate-180" : ""
                        }`}
                        aria-hidden="true"
                      />
                    </span>
                  </button>

                  {isOpen && (
                    <motion.div
                      initial={reduce ? false : { opacity: 0 }}
                      animate={{ opacity: 1 }}
                      transition={{ duration: 0.2 }}
                      className="grid grid-cols-1 gap-x-4 gap-y-5 border-t border-line bg-bg/40 pt-5 pb-6 sm:grid-cols-12"
                    >
                      <div className="sm:col-span-5">
                        <h4 className="text-[13px] text-muted-2">Why it was chosen</h4>
                        <ul className="mt-2 space-y-1.5 text-[14px] leading-relaxed text-ink/90">
                          <li>
                            {c.posts} post{c.posts === 1 ? "" : "s"} at{" "}
                            {formatINR(c.price_per_post)} each: {formatINR(c.amount)} in total.
                          </li>
                          <li className="num">
                            Likely {formatNumber(c.expected)} views in total across {c.posts} post
                            {c.posts === 1 ? "" : "s"} (80% range {formatNumber(c.low * c.posts)}–
                            {formatNumber(c.high * c.posts)}). Per post: {formatNumber(c.low)}–
                            {formatNumber(c.high)} views.
                          </li>
                          {facts.rank && (
                            <li className="num">
                              Ranked {facts.rank.pos} of {facts.rank.of} eligible creators on
                              likely views per rupee.
                            </li>
                          )}
                          {facts.fit !== null && (
                            <li className="num">Brief fit {facts.fit.toFixed(2)}.</li>
                          )}
                          {facts.capNote && <li>{sentenceCase(facts.capNote)}.</li>}
                        </ul>
                      </div>

                      <div className="sm:col-span-3 sm:border-l sm:border-line sm:pl-5">
                        <h4 className="text-[13px] text-muted-2">Chance to go live</h4>
                        <div className="num mt-2 flex flex-wrap gap-1.5">
                          {c.publish_chance.map((p, i) => (
                            <span
                              key={i}
                              className="inline-flex items-center rounded-[6px] border border-line bg-bg px-2 py-1 text-[13px] text-ink"
                            >
                              Post {i + 1}: {Math.round(p * 100)}%
                            </span>
                          ))}
                        </div>
                        <h4 className="mt-4 text-[13px] text-muted-2">Signals</h4>
                        <dl className="num mt-2 space-y-1 text-[14px] text-ink/90">
                          <div className="flex justify-between gap-3">
                            <dt className="text-muted-2">Audit risk</dt>
                            <dd className={RISK_TEXT[band.tone]}>
                              {band.value} · {band.label}
                            </dd>
                          </div>
                          <div className="flex justify-between gap-3">
                            <dt className="text-muted-2">Trend factor</dt>
                            <dd>{c.trend_factor.toFixed(2)}x</dd>
                          </div>
                        </dl>
                      </div>

                      <div className="sm:col-span-4 sm:border-l sm:border-line sm:pl-5">
                        <h4 className="text-[13px] text-muted-2">What the auditor checked</h4>
                        {c.reasons?.length ? (
                          <ul className="mt-2 space-y-2 text-[13px] leading-relaxed text-muted">
                            {c.reasons.map((r, i) => (
                              <li key={i} className="border-l border-line pl-3">
                                {r}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="mt-2 text-[13px] leading-relaxed text-muted">
                            {c.audit_risk === null
                              ? "The Campaign Auditor was off for this plan."
                              : "No audit concerns were recorded for this creator."}
                          </p>
                        )}
                      </div>
                    </motion.div>
                  )}
                </motion.li>
              );
            })}
          </AnimatePresence>
        </ul>
      </LayoutGroup>
    </div>
  );
}
