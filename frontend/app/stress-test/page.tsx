"use client";

import React, { useEffect, useState } from "react";
import {
  Activity,
  AlertOctagon,
  Clock,
  RefreshCw,
  Repeat,
  ShieldAlert,
  Zap,
} from "lucide-react";
import { AppNav } from "@/components/site/AppNav";
import { SiteFooter } from "@/components/site/SiteFooter";
import { Reveal } from "@/components/site/Reveal";
import { MoneyBar, type MoneySegment } from "@/components/money/MoneyBar";
import { fetchDefaultBrief, runStressTest } from "@/lib/api";
import { formatNumber, formatINR, shortCreatorId } from "@/lib/format";
import type {
  BriefData,
  Limits,
  PlanResponse,
  StressTestResponse,
  Toggles,
} from "@/types/campaign";

const FAULT_TYPES = [
  {
    id: "spike",
    name: "Spike",
    description: "Injects a suspicious 5x engagement spike inside a 14-day window.",
    tests: "Checks whether Campaign Auditor catches artificial result inflation and re-routes spend.",
    icon: Activity,
    tone: "text-excluded",
    dot: "bg-excluded",
  },
  {
    id: "gap",
    name: "Gap",
    description: "Simulates deleting one third of a creator's posting history.",
    tests: "Checks resilience to an irregular posting cadence and trailing inactivity.",
    icon: Clock,
    tone: "text-risk",
    dot: "bg-risk",
  },
  {
    id: "replacement",
    name: "Replacement",
    description: "Simulates replacing the creator's last 5 captions with an unrelated niche.",
    tests: "Checks topic drift and audience-mismatch detection.",
    icon: Repeat,
    tone: "text-accent",
    dot: "bg-accent",
  },
] as const;

interface SessionRun {
  timestamp: string;
  creatorId: string;
  creatorLabel: string;
  faultType: string;
  beforeMid: number;
  afterMid: number;
  changesCount: number;
}

const FIELD =
  "w-full rounded-[10px] border border-line bg-bg px-3.5 py-3 text-[15px] text-ink placeholder:text-muted-2 focus:border-accent focus:outline-none";

function SectionTick() {
  return <span className="h-5 w-[3px] shrink-0 self-center rounded-full bg-accent" aria-hidden="true" />;
}

function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-[16px] border border-line bg-panel p-5 sm:p-7 ${className}`}>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <SectionTick />
          <div>
            <h2 className="font-display text-[clamp(1.25rem,1.8vw,1.6rem)] leading-tight font-semibold tracking-[-0.02em] text-ink">
              {title}
            </h2>
            {subtitle && (
              <p className="mt-1.5 max-w-[62ch] text-[13px] leading-relaxed text-muted">
                {subtitle}
              </p>
            )}
          </div>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

/** Same totals as the plan page: per-post range times posts. */
function planSegments(plan: PlanResponse): MoneySegment[] {
  return plan.creators.map((c) => ({
    key: c.creator_id,
    label: c.creator_name || c.display_name || shortCreatorId(c.creator_id),
    amount: c.amount,
    posts: c.posts,
    low: c.low * c.posts,
    high: c.high * c.posts,
    risk: c.audit_risk,
  }));
}

function readJson<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const v = sessionStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}

const DEFAULT_TOGGLES: Toggles = {
  use_trend: true,
  use_audit: true,
  use_intel: true,
  use_live_llm: true,
};
const DEFAULT_LIMITS: Limits = { min_creators: 4, max_mega: 2, max_posts: 3, max_share: 0.35 };

export default function StressTestPage() {
  // Start from the server-safe defaults, then read this session's plan after mount.
  // That keeps the first client render equal to the server HTML (no hydration error).
  const [budget, setBudget] = useState<number>(1_000_000);
  const [brief, setBrief] = useState<BriefData | undefined>(undefined);
  const [toggles, setToggles] = useState<Toggles>(DEFAULT_TOGGLES);
  const [limits, setLimits] = useState<Limits>(DEFAULT_LIMITS);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [suggestedCreators, setSuggestedCreators] = useState<string[]>([]);
  const [faultCid, setFaultCid] = useState<string>("");
  const [faultType, setFaultType] = useState<"spike" | "gap" | "replacement">("spike");

  const [result, setResult] = useState<StressTestResponse | null>(null);
  const [history, setHistory] = useState<SessionRun[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const labelFor = (cid: string) => labels[cid] || shortCreatorId(cid);

  useEffect(() => {
    let active = true;
    (async () => {
      // Yield once, so state is not set during the effect body.
      await Promise.resolve();
      if (!active || typeof window === "undefined") return;
      const savedBudget = Number(sessionStorage.getItem("sir_last_budget"));
      if (Number.isFinite(savedBudget) && savedBudget > 0) setBudget(savedBudget);
      const savedBrief = readJson<BriefData | undefined>("sir_last_brief", undefined);
      if (savedBrief) setBrief(savedBrief);
      setToggles(readJson("sir_last_toggles", DEFAULT_TOGGLES));
      setLimits(readJson("sir_last_limits", DEFAULT_LIMITS));
      setLabels(readJson("sir_plan_labels", {}));
      const list = readJson<string[]>("sir_plan_creators", []);
      setSuggestedCreators(list);
      if (list[0]) setFaultCid(list[0]);
    })();
    fetchDefaultBrief()
      .then((res) => {
        if (active) setBrief((prev) => prev ?? res.brief);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  async function handleInjectFault() {
    if (!faultCid.trim()) {
      setError("Select or enter a creator ID to stress-test.");
      return;
    }
    if (!Number.isFinite(budget) || budget <= 0) {
      setError("Enter a budget above ₹0.");
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const res = await runStressTest({
        budget,
        brief,
        toggles,
        limits,
        fault_creator_id: faultCid.trim(),
        fault_type: faultType,
      });
      setResult(res);
      setHistory((prev) => [
        {
          timestamp: new Date().toLocaleTimeString(),
          creatorId: faultCid.trim(),
          creatorLabel: labelFor(faultCid.trim()),
          faultType,
          beforeMid: res.before.total.mid,
          afterMid: res.after.total.mid,
          changesCount: res.changes.length,
        },
        ...prev,
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Stress test failed.");
    } finally {
      setLoading(false);
    }
  }

  const delta = result ? result.after.total.mid - result.before.total.mid : 0;
  const deltaTone = delta < 0 ? "text-grad-warm" : "text-grad-ok";

  return (
    <>
      <AppNav />
      <main id="main" className="pb-24">
        <div className="shell pt-10 sm:pt-14">
          <div className="ambient max-w-[820px]">
            <div className="flex items-center gap-2.5">
              <span className="dot-live h-1.5 w-1.5 rounded-full bg-risk text-risk" aria-hidden="true" />
              <span className="eyebrow text-risk">Stress test</span>
            </div>
            <h1 className="display-lg mt-3 text-ink">
              Break it <span className="text-grad-warm">live.</span>
            </h1>
            <p className="lead mt-4 max-w-[56ch] text-muted">
              Challenge your plan. Inject a fault. See the damage, and how the optimizer responds.
            </p>
          </div>

          <div className="mt-10 space-y-8">
            {/* Fault injection lab */}
            <Reveal>
              <Panel
                title="Fault injection lab"
                subtitle="Before you spend the money, find out what happens when a backed creator fails."
              >
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  {FAULT_TYPES.map((f) => {
                    const Icon = f.icon;
                    const selected = faultType === f.id;
                    return (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setFaultType(f.id)}
                        aria-pressed={selected}
                        className={`press rounded-[12px] border p-4 text-left ${
                          selected
                            ? "border-accent bg-accent-soft"
                            : "border-line bg-bg hover:border-line-strong"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span
                            className={`inline-flex items-center gap-2 text-[13px] font-medium ${
                              selected ? "text-ink" : "text-muted"
                            }`}
                          >
                            <span className={`h-1.5 w-1.5 rounded-full ${f.dot}`} aria-hidden="true" />
                            {f.name}
                          </span>
                          <Icon className={`h-4 w-4 ${f.tone}`} strokeWidth={1.75} aria-hidden="true" />
                        </div>
                        <p className="mt-3 text-[13px] leading-relaxed text-ink/90">{f.description}</p>
                        <p className="mt-1.5 text-[12px] leading-relaxed text-muted-2">{f.tests}</p>
                      </button>
                    );
                  })}
                </div>

                <div className="mt-6 grid grid-cols-1 items-end gap-4 border-t border-line pt-6 md:grid-cols-12">
                  <div className="md:col-span-5">
                    <label htmlFor="fault-cid" className="mb-1.5 block text-[13px] text-muted">
                      Target creator
                    </label>
                    {suggestedCreators.length > 0 ? (
                      <select
                        id="fault-cid"
                        value={faultCid}
                        onChange={(e) => setFaultCid(e.target.value)}
                        className={FIELD}
                      >
                        {suggestedCreators.map((cid) => (
                          <option key={cid} value={cid} className="bg-panel text-ink">
                            {labelFor(cid)}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        id="fault-cid"
                        value={faultCid}
                        onChange={(e) => setFaultCid(e.target.value)}
                        placeholder="Paste a creator ID from the plan…"
                        className={FIELD}
                      />
                    )}
                    <p className="mt-1.5 text-[12px] leading-relaxed text-muted-2">
                      {suggestedCreators.length > 0
                        ? "These are the creators in your last plan."
                        : "No plan is saved in this session yet. Plan a campaign first, or paste an ID."}
                    </p>
                  </div>

                  <div className="md:col-span-3">
                    <label htmlFor="fault-budget" className="mb-1.5 block text-[13px] text-muted">
                      Budget (INR)
                    </label>
                    <input
                      id="fault-budget"
                      type="number"
                      value={budget}
                      onChange={(e) => {
                        const n = Number(e.target.value);
                        if (Number.isFinite(n) && n > 0) setBudget(Math.round(n));
                      }}
                      className={`${FIELD} num text-right`}
                    />
                  </div>

                  <div className="md:col-span-4">
                    <button
                      type="button"
                      onClick={handleInjectFault}
                      disabled={loading || !faultCid}
                      className="btn-accent inline-flex min-h-[48px] w-full items-center justify-center gap-2 rounded-full px-5 text-[14px] font-medium disabled:opacity-50"
                    >
                      {loading ? (
                        <RefreshCw className="h-4 w-4 animate-spin" aria-hidden="true" />
                      ) : (
                        <Zap className="h-4 w-4" aria-hidden="true" />
                      )}
                      {loading ? "Injecting fault & re-solving…" : "Inject fault"}
                    </button>
                  </div>
                </div>
              </Panel>
            </Reveal>

            {error && (
              <div
                role="alert"
                className="rounded-[12px] border border-excluded/30 bg-excluded-soft px-4 py-3.5 text-[14px] leading-relaxed text-ink"
              >
                {error}
              </div>
            )}

            {result && (
              <>
                {/* Before vs after stats */}
                <section aria-label="Before and after results">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded-[16px] border border-line bg-panel p-5">
                      <div className="flex items-center gap-2 text-[13px] text-muted">
                        <span className="h-1.5 w-1.5 rounded-full bg-muted-2" aria-hidden="true" />
                        Before: likely views
                      </div>
                      <div className="font-display num mt-4 text-[clamp(1.6rem,2.2vw,2rem)] leading-none font-semibold tracking-[-0.025em] text-ink">
                        {formatNumber(result.before.total.mid)}
                      </div>
                      <div className="num mt-2.5 text-[12px] text-muted-2">
                        80% range {formatNumber(result.before.total.low)}–
                        {formatNumber(result.before.total.high)} · {result.before.creators.length}{" "}
                        creators · {formatINR(result.before.spent)}
                      </div>
                    </div>

                    <div className="rounded-[16px] border border-line bg-panel p-5">
                      <div className="flex items-center gap-2 text-[13px] text-muted">
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            delta < 0 ? "bg-risk" : "bg-ok"
                          }`}
                          aria-hidden="true"
                        />
                        After: likely views
                      </div>
                      <div
                        className={`font-display num mt-4 text-[clamp(1.6rem,2.2vw,2rem)] leading-none font-semibold tracking-[-0.025em] ${
                          delta < 0 ? "text-risk" : "text-ok"
                        }`}
                      >
                        {formatNumber(result.after.total.mid)}
                      </div>
                      <div className="num mt-2.5 text-[12px] text-muted-2">
                        80% range {formatNumber(result.after.total.low)}–
                        {formatNumber(result.after.total.high)} · {result.after.creators.length}{" "}
                        creators · {formatINR(result.after.spent)}
                      </div>
                    </div>

                    <div className="rounded-[16px] border border-line bg-panel p-5">
                      <div className="flex items-center gap-2 text-[13px] text-muted">
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            delta < 0 ? "bg-excluded" : "bg-ok"
                          }`}
                          aria-hidden="true"
                        />
                        Result change
                      </div>
                      <div
                        className={`font-display num mt-4 text-[clamp(1.6rem,2.2vw,2rem)] leading-none font-semibold tracking-[-0.025em] ${deltaTone}`}
                      >
                        {delta >= 0 ? "+" : "−"}
                        {formatNumber(Math.abs(delta))}
                      </div>
                      <div className="mt-2.5 text-[12px] text-muted-2">Post-fault reallocation</div>
                    </div>

                    <div className="rounded-[16px] border border-line bg-panel p-5">
                      <div className="flex items-center gap-2 text-[13px] text-muted">
                        <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
                        Creators reallocated
                      </div>
                      <div className="font-display num text-grad-accent mt-4 text-[clamp(1.6rem,2.2vw,2rem)] leading-none font-semibold tracking-[-0.025em]">
                        {result.changes.length}
                      </div>
                      <div className="mt-2.5 truncate text-[12px] text-muted-2">
                        Fault on {labelFor(faultCid)}
                      </div>
                    </div>
                  </div>
                </section>

                {/* The money bar, before and after */}
                <Reveal>
                  <Panel
                    title="Where the money goes now"
                    subtitle="Each bar is the whole budget. Hover or tap a slice to see the creator, the posts, the cost and the likely views."
                  >
                    <div className="grid grid-cols-1 gap-x-10 gap-y-8 lg:grid-cols-2">
                      <div>
                        <div className="mb-1 text-[13px] text-muted">Before the fault</div>
                        <MoneyBar
                          budget={result.before.budget}
                          segments={planSegments(result.before)}
                          spent={result.before.spent}
                          remaining={result.before.remaining}
                          size="md"
                          resetKey={`before-${history.length}`}
                          caption="Plan before the fault"
                          meta={`Budget ${formatINR(result.before.budget)}`}
                        />
                      </div>
                      <div>
                        <div className="mb-1 text-[13px] text-muted">After re-solving</div>
                        <MoneyBar
                          budget={result.after.budget}
                          segments={planSegments(result.after)}
                          spent={result.after.spent}
                          remaining={result.after.remaining}
                          size="md"
                          resetKey={`after-${history.length}`}
                          caption="Plan after the fault"
                          meta={`Budget ${formatINR(result.after.budget)}`}
                        />
                      </div>
                    </div>
                  </Panel>
                </Reveal>

                {/* Allocation changes */}
                <Reveal delay={0.06}>
                  <Panel
                    title="Allocation changes"
                    subtitle="Exact post-count changes made by the MILP optimizer."
                  >
                    {result.changes.length === 0 ? (
                      <p className="border-t border-line pt-4 text-[14px] text-muted">
                        No creator allocations changed.
                      </p>
                    ) : (
                      <ul>
                        {result.changes.map((c) => (
                          <li
                            key={c.creator_id}
                            className="grid grid-cols-12 items-center gap-x-4 gap-y-1 border-t border-line py-3.5"
                          >
                            <span className="font-display col-span-8 truncate text-[16px] font-semibold tracking-[-0.01em] text-ink sm:col-span-8">
                              {c.display_name || labelFor(c.creator_id)}
                            </span>
                            <span
                              className={`num col-span-4 text-right text-[14px] font-medium ${
                                c.after_posts < c.before_posts ? "text-excluded" : "text-ok"
                              }`}
                            >
                              {c.before_posts} → {c.after_posts} posts
                            </span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </Panel>
                </Reveal>
              </>
            )}

            {!result && !loading && (
              <div className="flex flex-col items-center gap-2.5 rounded-[16px] border border-dashed border-line-strong bg-panel p-10 text-center">
                <ShieldAlert className="h-6 w-6 text-risk" strokeWidth={1.75} aria-hidden="true" />
                <p className="max-w-md text-[14px] leading-relaxed text-muted">
                  Pick a fault type and a creator above, then select{" "}
                  <strong className="font-medium text-ink">Inject fault</strong> to run a live
                  before and after stress test.
                </p>
              </div>
            )}

            {history.length > 0 && (
              <Reveal>
                <Panel
                  title="Session stress-test log"
                  subtitle="History for this session only. Nothing is saved to disk."
                  action={<AlertOctagon className="h-4 w-4 text-risk" aria-hidden="true" />}
                >
                  <ul>
                    {history.map((h, i) => (
                      <li
                        key={i}
                        className="grid grid-cols-12 items-center gap-x-4 gap-y-1 border-t border-line py-3.5 text-[13px]"
                      >
                        <span className="num col-span-12 text-muted-2 sm:col-span-2">
                          {h.timestamp}
                        </span>
                        <span className="col-span-12 truncate sm:col-span-5">
                          <span className="font-medium text-excluded">{h.faultType}</span>{" "}
                          <span className="text-muted">on</span>{" "}
                          <span className="text-ink">{h.creatorLabel}</span>
                        </span>
                        <span className="num col-span-12 text-muted sm:col-span-5 sm:text-right">
                          <span className="text-ink">{formatNumber(h.beforeMid)}</span> →{" "}
                          <span
                            className={
                              h.afterMid < h.beforeMid ? "font-medium text-risk" : "font-medium text-ok"
                            }
                          >
                            {formatNumber(h.afterMid)}
                          </span>{" "}
                          <span className="text-muted-2">· {h.changesCount} changes</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                </Panel>
              </Reveal>
            )}
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
