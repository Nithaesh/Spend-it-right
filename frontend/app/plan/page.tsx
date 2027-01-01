"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, RefreshCw } from "lucide-react";
import { AppNav, type PaletteItem } from "@/components/site/AppNav";
import { SiteFooter } from "@/components/site/SiteFooter";
import { PlanControls } from "@/components/plan/PlanControls";
import { PlanResults } from "@/components/plan/PlanResults";
import { ApproveDialog } from "@/components/plan/ApproveDialog";
import {
  ApiError,
  RequestCancelledError,
  approvePlan,
  fetchDefaultBrief,
  generatePlan,
  parseBrief,
} from "@/lib/api";
import { formatINR } from "@/lib/format";
import type {
  BriefData,
  LedgerSummary,
  Limits,
  LlmTelemetry,
  PlanResponse,
  Toggles,
} from "@/types/campaign";

const INITIAL_TOGGLES: Toggles = {
  use_trend: true,
  use_audit: true,
  use_intel: true,
  use_live_llm: true,
};

const LIMITS: Limits = { min_creators: 4, max_mega: 2, max_posts: 3, max_share: 0.35 };

const AGENT_LABELS: Record<keyof Toggles, string> = {
  use_trend: "Trend Scout",
  use_intel: "Influencer Intel",
  use_audit: "Campaign Auditor",
  use_live_llm: "Live LLM review",
};

type Status = "boot" | "idle" | "loading" | "ready" | "error";

interface PlanInput {
  budget: number;
  brief: BriefData;
  toggles: Toggles;
}

function briefToText(b: BriefData): string {
  return `${b.brand}\nGoal: ${b.goal}\nTopics: ${b.topics.join(", ")}\nAvoid: ${b.avoid.join(", ")}`;
}

function inputKey(budget: number, brief: BriefData, toggles: Toggles): string {
  return JSON.stringify({ budget: Math.round(budget), brief, toggles });
}

/** Plain-language list of what changed since the plan on the page was built. */
function describeChanges(
  last: PlanInput,
  budget: number,
  brief: BriefData,
  toggles: Toggles
): string {
  const parts: string[] = [];
  if (Math.round(budget) !== last.budget) {
    parts.push(`the budget is now ${formatINR(budget)} (the plan used ${formatINR(last.budget)})`);
  }
  if (JSON.stringify(brief) !== JSON.stringify(last.brief)) {
    parts.push("the brief or the topic chips changed");
  }
  const switched = (Object.keys(AGENT_LABELS) as Array<keyof Toggles>)
    .filter((k) => toggles[k] !== last.toggles[k])
    .map((k) => `${AGENT_LABELS[k]} is ${toggles[k] ? "on" : "off"}`);
  if (switched.length) parts.push(switched.join(", "));
  return parts.join("; ");
}

function scrollToId(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const header = document.querySelector("header")?.getBoundingClientRect().height ?? 72;
  const top = el.getBoundingClientRect().top + window.scrollY - header - 16;
  window.scrollTo({ top, behavior: reduce ? "auto" : "smooth" });
}

function PlanLoading({ budget, elapsed }: { budget: number; elapsed: number }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="rounded-[16px] border border-line bg-panel p-5 sm:p-7"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p className="font-display text-[clamp(1.3rem,2.2vw,1.7rem)] leading-tight font-semibold tracking-[-0.02em] text-ink">
          Finding the best mix for <span className="text-grad-accent">{formatINR(budget)}</span>.
        </p>
        <span className="num text-[13px] text-muted-2">{elapsed}s</span>
      </div>
      <p className="mt-2 max-w-[60ch] text-[14px] leading-relaxed text-muted">
        The planner checks trends, audit risk and view estimates, then solves the best split. The
        live LLM review checks the flagged conflicts after that. A run takes about 15 to 40
        seconds. Results appear as soon as the plan is ready.
      </p>
      <div className="skeleton mt-6 h-14 rounded-[10px] sm:h-20" aria-hidden="true" />
      <div className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-4" aria-hidden="true">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="skeleton h-12 rounded-[8px]" />
        ))}
      </div>
      <div className="mt-8 space-y-3" aria-hidden="true">
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="skeleton h-12 rounded-[8px]" />
        ))}
      </div>
    </div>
  );
}

function PlanIdle({
  budget,
  ready,
  loading,
  onRun,
}: {
  budget: number;
  ready: boolean;
  loading: boolean;
  onRun: () => void;
}) {
  if (!ready) {
    return (
      <div
        role="status"
        className="rounded-[16px] border border-line bg-panel p-6 text-[14px] text-muted sm:p-8"
      >
        Loading the example brief…
      </div>
    );
  }
  return (
    <div className="rounded-[16px] border border-line bg-panel p-6 sm:p-8">
      <div className="flex items-center gap-2.5">
        <span className="dot-live h-1.5 w-1.5 rounded-full bg-accent text-accent" aria-hidden="true" />
        <span className="eyebrow">Not started</span>
      </div>
      <h2 className="font-display mt-3 text-[clamp(1.5rem,2.4vw,2.1rem)] leading-tight font-semibold tracking-[-0.025em] text-ink">
        Ready when <span className="text-grad-accent">you are.</span>
      </h2>
      <p className="mt-2 max-w-[60ch] text-[15px] leading-relaxed text-muted">
        Nothing has run yet. Check the brief, the budget and the agents above. Then press{" "}
        <span className="text-ink">Plan campaign</span> to build the plan for{" "}
        <span className="num text-ink">{formatINR(budget)}</span>.
      </p>
      <ul className="mt-5 max-w-[62ch] space-y-1.5 text-[14px] leading-relaxed text-muted-2">
        <li>· A run calls the planner and, when the switch is on, the live LLM review.</li>
        <li>· A run takes about 15 to 40 seconds.</li>
        <li>· The planner saves the plan to outputs/plan.json. Nothing runs until you press the button.</li>
      </ul>
      <button
        type="button"
        onClick={onRun}
        disabled={loading}
        className="btn-accent mt-6 inline-flex min-h-[48px] items-center gap-2 rounded-full px-6 text-[15px] font-medium disabled:opacity-60"
      >
        <ArrowRight className="h-4 w-4" aria-hidden="true" />
        Plan this campaign
      </button>
    </div>
  );
}

function ErrorPanel({ message, onRetry }: { message: string | null; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-[16px] border border-excluded/30 bg-panel p-6 sm:p-8">
      <h2 className="font-display text-[clamp(1.4rem,2.4vw,1.9rem)] leading-tight font-semibold tracking-[-0.02em] text-ink">
        The planner did not return a plan.
      </h2>
      <p className="mt-2 max-w-[64ch] text-[15px] leading-relaxed text-muted">
        {message || "Check that the backend is running, then try again."}
      </p>
      <button
        type="button"
        onClick={onRetry}
        className="press mt-5 inline-flex min-h-[44px] items-center gap-2 rounded-full bg-ink px-5 text-[14px] font-medium text-bg hover:opacity-90"
      >
        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
        Try again
      </button>
    </div>
  );
}

export default function PlanPage() {
  const [defaultBrief, setDefaultBrief] = useState<BriefData | null>(null);
  const [topics, setTopics] = useState<string[]>([]);

  const [briefText, setBriefText] = useState("");
  const [brief, setBrief] = useState<BriefData | undefined>(undefined);
  const [budget, setBudget] = useState<number>(1_000_000);
  const [toggles, setToggles] = useState<Toggles>(INITIAL_TOGGLES);

  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [ledger, setLedger] = useState<LedgerSummary | null>(null);
  const [telemetry, setTelemetry] = useState<LlmTelemetry | null>(null);
  const [decisionsCount, setDecisionsCount] = useState(0);
  /** Inputs that built the plan on the page. Null until the first plan arrives. */
  const [lastRun, setLastRun] = useState<PlanInput | null>(null);

  const [status, setStatus] = useState<Status>("boot");
  const [error, setError] = useState<string | null>(null);
  const [briefError, setBriefError] = useState<string | null>(null);
  const [parsing, setParsing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [runSeq, setRunSeq] = useState(0);
  const [askSignal, setAskSignal] = useState(0);

  const planRef = useRef<PlanResponse | null>(null);
  const startedRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const briefRef = useRef<HTMLTextAreaElement>(null);

  const executePlan = useCallback(async (input: PlanInput) => {
    if (!Number.isFinite(input.budget) || input.budget <= 0) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setError(null);
    setStatus("loading");
    startedRef.current = performance.now();
    setElapsed(0);
    setRunSeq((s) => s + 1);
    try {
      const res = await generatePlan(
        {
          budget: Math.round(input.budget),
          brief: input.brief,
          toggles: input.toggles,
          limits: LIMITS,
        },
        ctrl.signal
      );
      if (abortRef.current !== ctrl) return;
      planRef.current = res.plan;
      setPlan(res.plan);
      setLedger(res.ledger);
      setTelemetry(res.llm_telemetry);
      setDecisionsCount(Array.isArray(res.decisions) ? res.decisions.length : 0);
      setLastRun({
        budget: Math.round(input.budget),
        brief: input.brief,
        toggles: input.toggles,
      });
      setStatus("ready");
      try {
        sessionStorage.setItem("sir_last_budget", String(Math.round(input.budget)));
        sessionStorage.setItem("sir_last_toggles", JSON.stringify(input.toggles));
        sessionStorage.setItem("sir_last_limits", JSON.stringify(LIMITS));
        sessionStorage.setItem("sir_last_brief", JSON.stringify(input.brief));
        sessionStorage.setItem(
          "sir_plan_creators",
          JSON.stringify(res.plan.creators.map((c) => c.creator_id))
        );
        const labels: Record<string, string> = {};
        for (const c of res.plan.creators) {
          labels[c.creator_id] = c.display_name || c.creator_name || c.creator_id;
        }
        sessionStorage.setItem("sir_plan_labels", JSON.stringify(labels));
      } catch {
        // sessionStorage can be blocked; the stress test then falls back to its defaults.
      }
    } catch (err) {
      if (err instanceof RequestCancelledError) return;
      if (abortRef.current !== ctrl) return;
      setError(
        err instanceof ApiError
          ? err.message
          : "The planner could not finish this plan. Check the backend, then try again."
      );
      setStatus(planRef.current ? "ready" : "error");
    }
  }, []);

  // First load: read the example brief into the controls. No plan runs until the user asks.
  useEffect(() => {
    const ctrl = new AbortController();
    (async () => {
      try {
        const res = await fetchDefaultBrief(ctrl.signal);
        if (ctrl.signal.aborted) return;
        setDefaultBrief(res.brief);
        setTopics(res.topics ?? []);
        setBrief(res.brief);
        setBudget(res.brief.budget);
        setBriefText(briefToText(res.brief));
        setStatus("idle");
      } catch (err) {
        if (err instanceof RequestCancelledError || ctrl.signal.aborted) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Could not load the example brief. Check the backend, then try again."
        );
        setStatus("error");
      }
    })();
    return () => ctrl.abort();
  }, []);

  // Cancel any request in flight when the page unmounts.
  useEffect(() => () => abortRef.current?.abort(), []);

  // Honest elapsed timer while a plan is being solved (ticking only, no fake progress).
  useEffect(() => {
    if (status !== "loading") return;
    const id = window.setInterval(() => {
      setElapsed(Math.floor((performance.now() - startedRef.current) / 1000));
    }, 500);
    return () => window.clearInterval(id);
  }, [status, runSeq]);

  const runNow = useCallback(() => {
    if (!brief || status === "loading") return;
    executePlan({ budget, brief, toggles });
  }, [brief, budget, toggles, status, executePlan]);

  const hasPlan = !!plan;
  const dirty =
    !!brief && !!lastRun && inputKey(budget, brief, toggles) !== inputKey(lastRun.budget, lastRun.brief, lastRun.toggles);
  const changes = lastRun && brief ? describeChanges(lastRun, budget, brief, toggles) : "";

  async function handleParseBrief() {
    if (!briefText.trim() || parsing) return;
    setBriefError(null);
    setParsing(true);
    const ctrl = new AbortController();
    try {
      const res = await parseBrief(briefText, budget, ctrl.signal);
      setBrief(res.brief);
      if (res.brief.budget && res.brief.budget !== budget) setBudget(res.brief.budget);
    } catch (err) {
      if (err instanceof RequestCancelledError) return;
      setBriefError(
        err instanceof ApiError
          ? err.message
          : "Could not read the brief. Try again, or edit the chips below by hand."
      );
    } finally {
      setParsing(false);
    }
  }

  function handleExample() {
    if (!defaultBrief) {
      setBriefError("The example brief has not loaded yet. Check the backend, then try again.");
      return;
    }
    setBriefError(null);
    setBriefText(briefToText(defaultBrief));
    setBrief(defaultBrief);
    setBudget(defaultBrief.budget);
  }

  async function handleApprove() {
    if (!plan || approving) return;
    setApproving(true);
    try {
      const res = await approvePlan(plan);
      planRef.current = res.plan;
      setPlan(res.plan);
      setConfirmOpen(false);
    } catch (err) {
      setConfirmOpen(false);
      setError(
        err instanceof ApiError
          ? err.message
          : "Approval did not go through. Check the backend, then try again."
      );
    } finally {
      setApproving(false);
    }
  }

  function retry() {
    if (!brief) {
      window.location.reload();
      return;
    }
    executePlan({ budget, brief, toggles });
  }

  const paletteItems: PaletteItem[] = useMemo(
    () => [
      {
        id: "action-run",
        label: `Plan at ${formatINR(budget)}`,
        hint: "Run",
        group: "Actions",
        run: runNow,
      },
      {
        id: "action-example",
        label: "Use the example brief",
        hint: "Brief",
        group: "Actions",
        run: handleExample,
      },
      {
        id: "action-focus-brief",
        label: "Edit the campaign brief",
        hint: "Brief",
        group: "Actions",
        run: () => {
          window.scrollTo({ top: 0, behavior: "smooth" });
          briefRef.current?.focus();
        },
      },
      {
        id: "action-ask",
        label: "Ask about this plan",
        hint: "Drawer",
        group: "Actions",
        run: () => setAskSignal((s) => s + 1),
      },
      {
        id: "action-approve",
        label: "Approve this plan",
        hint: "Save",
        group: "Actions",
        run: () => {
          if (planRef.current && !planRef.current.approved) setConfirmOpen(true);
        },
      },
      {
        id: "jump-backed",
        label: "Jump to backed creators",
        hint: "Section",
        group: "On this page",
        run: () => scrollToId("backed"),
      },
      {
        id: "jump-left-out",
        label: "Jump to left out",
        hint: "Section",
        group: "On this page",
        run: () => scrollToId("left-out"),
      },
      {
        id: "jump-changes",
        label: "Jump to what would change this plan",
        hint: "Section",
        group: "On this page",
        run: () => scrollToId("changes"),
      },
      {
        id: "jump-flip",
        label: "Jump to flip points",
        hint: "Section",
        group: "On this page",
        run: () => scrollToId("flip"),
      },
      {
        id: "jump-approve",
        label: "Jump to approval",
        hint: "Section",
        group: "On this page",
        run: () => scrollToId("approve"),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [budget, runNow, defaultBrief]
  );

  return (
    <>
      <AppNav paletteItems={paletteItems} />
      <main id="main" className="shell pt-10 pb-24 sm:pt-14">
        <div className="ambient max-w-[820px]">
          <h1 className="display-lg text-ink">
            Plan a <span className="text-grad-accent">campaign.</span>
          </h1>
          <p className="lead mt-4 max-w-[54ch] text-muted">
            Set the budget and the brief. Press <span className="text-ink">Plan campaign</span>.
            The planner returns a mix, a likely range, and the reason for every pick.
          </p>
        </div>

        <div className="mt-8">
          <PlanControls
            briefText={briefText}
            onBriefText={setBriefText}
            brief={brief}
            onBriefChange={(b) => setBrief(b)}
            topics={topics}
            budget={budget}
            onBudget={setBudget}
            toggles={toggles}
            onToggle={(key) => setToggles((prev) => ({ ...prev, [key]: !prev[key] }))}
            parsing={parsing}
            onParse={handleParseBrief}
            onExample={handleExample}
            loading={status === "loading"}
            onRun={runNow}
            briefRef={briefRef}
            hasPlan={hasPlan}
            dirty={dirty}
          />
          {briefError && (
            <p role="alert" className="mt-3 text-[14px] leading-relaxed text-excluded">
              {briefError}
            </p>
          )}
        </div>

        <div className="mt-10" aria-busy={status === "loading"}>
          {status === "loading" && !plan && <PlanLoading budget={budget} elapsed={elapsed} />}

          {status === "error" && !plan && <ErrorPanel message={error} onRetry={retry} />}

          {(status === "idle" || status === "boot") && !plan && (
            <PlanIdle
              budget={budget}
              ready={status === "idle"}
              loading={false}
              onRun={runNow}
            />
          )}

          {plan && (
            <>
              {status === "loading" && (
                <div
                  role="status"
                  className="mb-6 flex items-center gap-3 rounded-[10px] border border-accent/30 bg-accent-soft px-4 py-3 text-[14px] text-ink"
                >
                  <RefreshCw className="h-4 w-4 shrink-0 animate-spin text-accent" aria-hidden="true" />
                  <span>
                    Planning for <span className="num">{formatINR(budget)}</span>. The last
                    finished plan stays on screen until the new one arrives ({elapsed}s).
                  </span>
                </div>
              )}

              {dirty && status !== "loading" && (
                <div
                  role="status"
                  className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-[12px] border border-risk/40 bg-risk-soft px-4 py-3.5 text-[14px] text-ink"
                >
                  <span className="flex min-w-0 items-start gap-2.5">
                    <span className="dot-live mt-1.5 h-2 w-2 shrink-0 rounded-full bg-risk text-risk" aria-hidden="true" />
                    <span>
                      <span className="font-medium text-risk">Not planned yet.</span> Since this
                      plan was built, {changes}. The sections below still show the older plan.
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={runNow}
                    className="btn-accent inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-full px-5 text-[14px] font-medium"
                  >
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                    Plan for {formatINR(budget)}
                  </button>
                </div>
              )}

              {error && status !== "loading" && (
                <div
                  role="alert"
                  className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-excluded/30 bg-excluded-soft px-4 py-3 text-[14px] text-ink"
                >
                  <span>{error} Showing the last plan that worked.</span>
                  <button
                    type="button"
                    onClick={retry}
                    className="press inline-flex min-h-[40px] items-center rounded-full bg-ink px-4 text-[13px] font-medium text-bg hover:opacity-90"
                  >
                    Try again
                  </button>
                </div>
              )}

              <p className="sr-only" aria-live="polite">
                {status === "ready"
                  ? `Plan ready. ${plan.creators.length} creators, ${formatINR(plan.spent)} placed.`
                  : ""}
              </p>

              <PlanResults
                plan={plan}
                ledger={ledger}
                telemetry={telemetry}
                decisionsCount={decisionsCount}
                approving={approving}
                onOpenApprove={() => setConfirmOpen(true)}
                toggles={toggles}
                limits={LIMITS}
                brief={brief}
                onApplyBudget={(n) => setBudget(n)}
                askSignal={askSignal}
              />
            </>
          )}
        </div>
      </main>

      <SiteFooter />

      <ApproveDialog
        open={confirmOpen}
        title="Approve this plan?"
        description={
          plan
            ? `This marks the ${formatINR(plan.spent)} plan across ${plan.creators.length} creators as approved and saves it to outputs/plan.json. It does not pay anyone.`
            : ""
        }
        confirmLabel="Approve plan"
        loading={approving}
        onConfirm={handleApprove}
        onCancel={() => setConfirmOpen(false)}
      />
    </>
  );
}
