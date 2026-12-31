"use client";

import React, { useMemo, useState } from "react";
import { useReducedMotion } from "motion/react";
import { ArrowRight, Pencil, Plus, RefreshCw, X } from "lucide-react";
import { CountUp } from "@/components/money/CountUp";
import { formatINR } from "@/lib/format";
import { topicLabel } from "@/lib/planText";
import type { BriefData, Toggles } from "@/types/campaign";

export const BUDGET_STEPS = [
  20_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_500_000, 5_000_000, 10_000_000,
];

const AGENT_TOGGLES: Array<{ key: keyof Toggles; label: string; hint: string }> = [
  { key: "use_trend", label: "Trend Scout", hint: "Topic growth" },
  { key: "use_intel", label: "Influencer Intel", hint: "View predictions" },
  { key: "use_audit", label: "Campaign Auditor", hint: "Data checks" },
  { key: "use_live_llm", label: "Live LLM review", hint: "Conflict notes" },
];

const FIELD =
  "w-full rounded-[10px] border border-line bg-bg px-3.5 py-3 text-[15px] text-ink placeholder:text-muted-2 focus:border-accent focus:outline-none";

function nearestStepIndex(budget: number): number {
  let best = 0;
  let gap = Infinity;
  BUDGET_STEPS.forEach((step, i) => {
    const d = Math.abs(step - budget);
    if (d < gap) {
      gap = d;
      best = i;
    }
  });
  return best;
}

function SwitchVisual({ on }: { on: boolean }) {
  const reduce = useReducedMotion();
  return (
    <span
      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors ${
        on ? "border-accent bg-accent" : "border-line-strong bg-panel-2"
      }`}
      aria-hidden="true"
    >
      <span
        className="absolute left-[3px] h-4 w-4 rounded-full bg-ink"
        style={{
          transform: `translateX(${on ? 20 : 0}px)`,
          transition: reduce ? "none" : "transform 250ms cubic-bezier(0.34, 1.56, 0.64, 1)",
        }}
      />
    </span>
  );
}

export function PlanControls({
  briefText,
  onBriefText,
  brief,
  onBriefChange,
  topics,
  budget,
  onBudget,
  toggles,
  onToggle,
  parsing,
  onParse,
  onExample,
  loading,
  onRun,
  briefRef,
  hasPlan,
  dirty,
}: {
  briefText: string;
  onBriefText: (v: string) => void;
  brief?: BriefData;
  onBriefChange: (b: BriefData) => void;
  topics: string[];
  budget: number;
  onBudget: (n: number) => void;
  toggles: Toggles;
  onToggle: (key: keyof Toggles) => void;
  parsing: boolean;
  onParse: () => void;
  onExample: () => void;
  loading: boolean;
  onRun: () => void;
  briefRef?: React.RefObject<HTMLTextAreaElement | null>;
  /** A plan is already on the page. */
  hasPlan: boolean;
  /** The controls differ from the plan on the page. */
  dirty: boolean;
}) {
  const [editing, setEditing] = useState<"brand" | "goal" | null>(null);
  const [draft, setDraft] = useState("");

  const availableTopics = useMemo(
    () => topics.filter((t) => !(brief?.topics ?? []).includes(t)),
    [topics, brief]
  );

  const stepIndex = nearestStepIndex(budget);

  function startEdit(field: "brand" | "goal") {
    if (!brief) return;
    setEditing(field);
    setDraft(brief[field]);
  }

  function commitEdit() {
    if (!brief || !editing) return;
    const next = draft.trim();
    if (next && next !== brief[editing]) onBriefChange({ ...brief, [editing]: next });
    setEditing(null);
  }

  const chip =
    "inline-flex min-h-[44px] items-center gap-1.5 rounded-full border border-line bg-bg pl-3.5 pr-1.5 text-[13px] text-ink";

  return (
    <section
      aria-label="Brief and budget"
      className="rounded-[16px] border border-line bg-panel p-5 sm:p-7"
    >
      <div className="grid grid-cols-1 gap-x-10 gap-y-6 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <label htmlFor="brief" className="text-[13px] text-muted">
              Campaign brief
            </label>
            <button
              type="button"
              onClick={onExample}
              className="press inline-flex min-h-[44px] items-center rounded-full border border-line px-4 text-[13px] text-ink hover:border-line-strong"
            >
              Use the example brief
            </button>
          </div>
          <textarea
            id="brief"
            ref={briefRef}
            rows={3}
            value={briefText}
            onChange={(e) => onBriefText(e.target.value)}
            placeholder="Describe the brand, the goal, the topics to use and what to avoid."
            className={`${FIELD} mt-2 resize-y leading-relaxed`}
          />
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={onParse}
              disabled={parsing || !briefText.trim()}
              className="press inline-flex min-h-[44px] items-center gap-2 rounded-full border border-line px-4 text-[13px] text-ink hover:border-line-strong disabled:opacity-50"
            >
              {parsing && <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
              {parsing ? "Reading the brief…" : "Read the brief"}
            </button>
            <span className="text-[13px] text-muted-2">
              We turn your text into a brand, a goal, topics and things to avoid.
            </span>
          </div>
        </div>

        <div className="lg:col-span-5">
          <div className="flex items-end justify-between gap-4">
            <div>
              <label htmlFor="plan-budget" className="text-[13px] text-muted">
                Budget
              </label>
              <div className="mt-1 flex items-baseline gap-1">
                <span className="font-display text-grad-accent text-[24px] leading-none font-semibold">₹</span>
                <CountUp
                  value={budget}
                  format={(v) => Math.round(v).toLocaleString("en-IN")}
                  className="font-display num text-grad-accent text-[32px] leading-none font-semibold tracking-[-0.02em]"
                  ariaLabel={`Budget ${formatINR(budget)}`}
                />
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="text-[13px] text-muted-2">Type</span>
              <input
                type="number"
                min={20_000}
                step={5_000}
                value={budget}
                onChange={(e) => {
                  const n = Number(e.target.value);
                  if (Number.isFinite(n) && n > 0) onBudget(Math.round(n));
                }}
                aria-label="Budget in rupees"
                className="num w-[116px] rounded-[8px] border border-line bg-bg px-2.5 py-1.5 text-right text-[14px] text-ink focus:border-accent focus:outline-none"
              />
            </div>
          </div>
          <input
            id="plan-budget"
            type="range"
            min={0}
            max={BUDGET_STEPS.length - 1}
            step={1}
            value={stepIndex}
            onChange={(e) => onBudget(BUDGET_STEPS[Number(e.target.value)])}
            aria-valuetext={formatINR(budget)}
            className="budget-slider mt-2"
          />
          <div className="num flex justify-between text-[12px] text-muted-2">
            <span>{formatINR(BUDGET_STEPS[0])}</span>
            <span>{formatINR(BUDGET_STEPS[BUDGET_STEPS.length - 1])}</span>
          </div>
          <p className="mt-1 text-[13px] leading-relaxed text-muted-2">
            Change the budget, the brief or the agents. Then press{" "}
            <span className="text-ink">Plan campaign</span>. Nothing runs by itself.
          </p>
        </div>
      </div>

      {/* Editable chips from the parsed brief */}
      {(brief || briefText) && (
        <div className="mt-6 border-t border-line pt-5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="text-[13px] text-muted">Read as</span>
            {!brief && <span className="text-[13px] text-muted-2">Press “Read the brief” to see the chips.</span>}
          </div>

          {brief && (
            <div className="mt-3 flex flex-wrap gap-2">
              {/* Brand */}
              <div className={chip}>
                <span className="text-muted-2">Brand</span>
                {editing === "brand" ? (
                  <input
                    autoFocus
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    onBlur={commitEdit}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commitEdit();
                      if (e.key === "Escape") setEditing(null);
                    }}
                    aria-label="Brand"
                    className="w-[170px] bg-transparent text-ink outline-none"
                  />
                ) : (
                  <button
                    type="button"
                    onClick={() => startEdit("brand")}
                    className="inline-flex items-center gap-1.5 text-ink hover:text-accent"
                    aria-label={`Edit brand: ${brief.brand}`}
                  >
                    {brief.brand}
                    <Pencil className="h-3 w-3 text-muted-2" aria-hidden="true" />
                  </button>
                )}
              </div>

              {/* Goal */}
              <div className={chip}>
                <span className="text-muted-2">Goal</span>
                {editing === "goal" ? (
                  <input
                    autoFocus
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    onBlur={commitEdit}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commitEdit();
                      if (e.key === "Escape") setEditing(null);
                    }}
                    aria-label="Goal"
                    className="w-[190px] bg-transparent text-ink outline-none"
                  />
                ) : (
                  <button
                    type="button"
                    onClick={() => startEdit("goal")}
                    className="inline-flex items-center gap-1.5 text-ink hover:text-accent"
                    aria-label={`Edit goal: ${brief.goal}`}
                  >
                    {brief.goal}
                    <Pencil className="h-3 w-3 text-muted-2" aria-hidden="true" />
                  </button>
                )}
              </div>

              {/* Topics */}
              {brief.topics.map((t) => (
                <div key={t} className={chip}>
                  <span>{topicLabel(t)}</span>
                  <button
                    type="button"
                    aria-label={`Remove topic ${topicLabel(t)}`}
                    onClick={() =>
                      onBriefChange({ ...brief, topics: brief.topics.filter((x) => x !== t) })
                    }
                    className="inline-flex h-8 w-8 items-center justify-center rounded-full text-muted hover:bg-panel-2 hover:text-ink"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              ))}

              {availableTopics.length > 0 && (
                <div className={chip}>
                  <Plus className="h-3.5 w-3.5 text-muted-2" aria-hidden="true" />
                  <select
                    value=""
                    onChange={(e) => {
                      const t = e.target.value;
                      if (t) onBriefChange({ ...brief, topics: [...brief.topics, t] });
                    }}
                    aria-label="Add a topic"
                    className="min-h-[42px] bg-transparent pr-1.5 text-[13px] text-muted outline-none hover:text-ink"
                  >
                    <option value="">Add topic</option>
                    {availableTopics.map((t) => (
                      <option key={t} value={t} className="bg-panel text-ink">
                        {topicLabel(t)}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {/* Avoid */}
              {brief.avoid.map((a) => (
                <div key={a} className={chip}>
                  <span className="text-muted-2">Avoid</span>
                  <span>{a}</span>
                  <button
                    type="button"
                    aria-label={`Remove avoid rule ${a}`}
                    onClick={() => onBriefChange({ ...brief, avoid: brief.avoid.filter((x) => x !== a) })}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-full text-muted hover:bg-panel-2 hover:text-ink"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Agents + run */}
      <div className="mt-6 border-t border-line pt-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-[13px] text-muted">Agents on for this plan</span>
          <div className="flex flex-wrap items-center gap-3">
            {dirty && !loading && (
              <span className="inline-flex items-center gap-1.5 text-[13px] text-risk" role="status">
                <span className="dot-live h-1.5 w-1.5 rounded-full bg-risk text-risk" aria-hidden="true" />
                {hasPlan ? "Changes not planned yet" : "Not planned yet"}
              </span>
            )}
            <button
              type="button"
              onClick={onRun}
              disabled={loading || !brief}
              className={`inline-flex min-h-[48px] items-center gap-2 rounded-full px-6 text-[14px] font-medium disabled:opacity-60 ${
                dirty && !loading ? "btn-accent dirty-ring" : "press btn-accent"
              }`}
            >
              {loading ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {loading ? "Planning…" : hasPlan ? (dirty ? "Plan campaign" : "Plan again") : "Plan campaign"}
            </button>
          </div>
        </div>
        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {AGENT_TOGGLES.map((t) => {
            const on = toggles[t.key];
            return (
              <button
                key={t.key}
                type="button"
                role="switch"
                aria-checked={on}
                onClick={() => onToggle(t.key)}
                className="press flex min-h-[56px] items-center justify-between gap-3 rounded-[10px] border border-line bg-bg px-3.5 py-2 text-left hover:border-line-strong"
              >
                <span className="min-w-0">
                  <span className="block truncate text-[14px] text-ink">{t.label}</span>
                  <span className="block truncate text-[12px] text-muted-2">
                    {t.hint} · {on ? "On" : "Off"}
                  </span>
                </span>
                <SwitchVisual on={on} />
              </button>
            );
          })}
        </div>
        <p className="mt-4 text-[13px] leading-relaxed text-muted-2">
          Hard rules: at least 4 creators, at most 2 channels above 10 lakh followers, at most 3
          posts from one creator, and no creator gets more than 35% of the budget.
        </p>
      </div>
    </section>
  );
}
