"use client";

import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, AlertOctagon, Clock, Repeat, ShieldAlert, Zap } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ErrorBanner, MetricCard, SectionCard } from "@/components/common/UiPrimitives";
import { fetchDefaultBrief, runStressTest } from "@/lib/api";
import { formatINR, formatNumber, shortCreatorId } from "@/lib/format";
import type { BriefData, Limits, StressTestResponse, Toggles } from "@/types/campaign";

const FAULT_TYPES = [
  {
    id: "spike",
    name: "SPIKE",
    description: "Injects a suspicious 5x engagement spike inside a 14-day window.",
    tests: "Tests whether Campaign Auditor catches artificial result inflation and re-routes spend.",
    icon: Activity,
  },
  {
    id: "gap",
    name: "GAP",
    description: "Simulates deleting 1/3 of a creator's posting history.",
    tests: "Tests resilience to irregular posting cadence and trailing inactivity.",
    icon: Clock,
  },
  {
    id: "replacement",
    name: "REPLACEMENT",
    description: "Simulates replacing the creator's last 5 captions with an unrelated niche.",
    tests: "Tests topic drift and audience-mismatch detection.",
    icon: Repeat,
  },
] as const;

interface SessionRun {
  timestamp: string;
  creatorId: string;
  faultType: string;
  beforeMid: number;
  afterMid: number;
  changesCount: number;
}

export default function StressTestPage() {
  const [budget, setBudget] = useState<number>(() => {
    if (typeof window === "undefined") return 1_000_000;
    const v = sessionStorage.getItem("sir_last_budget");
    return v ? Number(v) : 1_000_000;
  });
  const [brief, setBrief] = useState<BriefData | undefined>(() => {
    if (typeof window === "undefined") return undefined;
    const v = sessionStorage.getItem("sir_last_brief");
    return v ? JSON.parse(v) : undefined;
  });
  const [toggles] = useState<Toggles>(() => {
    if (typeof window === "undefined") {
      return { use_trend: true, use_audit: true, use_intel: true, use_live_llm: true };
    }
    const v = sessionStorage.getItem("sir_last_toggles");
    return v ? JSON.parse(v) : { use_trend: true, use_audit: true, use_intel: true, use_live_llm: true };
  });
  const [limits] = useState<Limits>(() => {
    if (typeof window === "undefined") {
      return { min_creators: 4, max_mega: 2, max_posts: 3, max_share: 0.35 };
    }
    const v = sessionStorage.getItem("sir_last_limits");
    return v ? JSON.parse(v) : { min_creators: 4, max_mega: 2, max_posts: 3, max_share: 0.35 };
  });
  const [suggestedCreators] = useState<string[]>(() => {
    if (typeof window === "undefined") return [];
    const v = sessionStorage.getItem("sir_plan_creators");
    return v ? JSON.parse(v) : [];
  });
  const [faultCid, setFaultCid] = useState<string>(() => {
    if (typeof window === "undefined") return "";
    const v = sessionStorage.getItem("sir_plan_creators");
    const list = v ? (JSON.parse(v) as string[]) : [];
    return list[0] ?? "";
  });
  const [faultType, setFaultType] = useState<"spike" | "gap" | "replacement">("spike");

  const [result, setResult] = useState<StressTestResponse | null>(null);
  const [history, setHistory] = useState<SessionRun[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchDefaultBrief()
      .then((res) => {
        setBrief((prev) => prev ?? res.brief);
      })
      .catch(() => {});
  }, []);

  async function handleInjectFault() {
    if (!faultCid.trim()) {
      setError("Select or enter a creator ID to stress-test.");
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

  const comparisonData = result
    ? [
        {
          metric: "Mid Expected",
          Before: result.before.total.mid,
          After: result.after.total.mid,
        },
        {
          metric: "Low (10th)",
          Before: result.before.total.low,
          After: result.after.total.low,
        },
        {
          metric: "High (90th)",
          Before: result.before.total.high,
          After: result.after.total.high,
        },
      ]
    : [];

  return (
    <AppShell
      title="BREAK IT LIVE"
      subtitle="Challenge your campaign plan. Inject faults. Understand the damage. See how the optimizer responds."
    >
      <div className="space-y-6 pb-12">
        <SectionCard
          title="Fault Injection Laboratory"
          subtitle="Before spending the money, find out what happens when a backed creator fails."
        >
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-5">
            {FAULT_TYPES.map((f) => {
              const Icon = f.icon;
              const selected = faultType === f.id;
              return (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setFaultType(f.id)}
                  className={`text-left rounded-xl p-4 border transition ${
                    selected
                      ? "bg-[#F16F7E]/10 border-[#F16F7E]/50"
                      : "bg-[#101116] border-white/[0.08] hover:border-white/[0.16]"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono font-bold text-[#F3F3F7]">{f.name}</span>
                    <Icon className={`w-4 h-4 ${selected ? "text-[#F16F7E]" : "text-[#737585]"}`} />
                  </div>
                  <p className="text-xs text-[#A1A2B0] mt-2">{f.description}</p>
                  <p className="text-[11px] text-[#737585] mt-1">{f.tests}</p>
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-end">
            <div className="md:col-span-5">
              <label className="block text-xs text-[#A1A2B0] mb-1.5">
                Target Creator ID
              </label>
              {suggestedCreators.length > 0 ? (
                <select
                  value={faultCid}
                  onChange={(e) => setFaultCid(e.target.value)}
                  className="w-full rounded-xl bg-[#101116] border border-white/[0.08] px-3 py-2.5 text-xs font-mono text-[#F3F3F7] focus:outline-none focus:border-[#F16F7E]"
                >
                  {suggestedCreators.map((cid) => (
                    <option key={cid} value={cid}>
                      {cid}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  value={faultCid}
                  onChange={(e) => setFaultCid(e.target.value)}
                  placeholder="Paste a creator ID from the workspace…"
                  className="w-full rounded-xl bg-[#101116] border border-white/[0.08] px-3 py-2.5 text-xs font-mono text-[#F3F3F7] focus:outline-none focus:border-[#F16F7E]"
                />
              )}
            </div>

            <div className="md:col-span-3">
              <label className="block text-xs text-[#A1A2B0] mb-1.5">Budget (INR)</label>
              <input
                type="number"
                value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
                className="w-full rounded-xl bg-[#101116] border border-white/[0.08] px-3 py-2.5 text-xs font-mono tabular-nums text-[#F3F3F7]"
              />
            </div>

            <div className="md:col-span-4">
              <button
                type="button"
                onClick={handleInjectFault}
                disabled={loading || !faultCid}
                className="w-full rounded-xl bg-[#F16F7E] hover:bg-[#f48290] disabled:opacity-50 text-[#090A0E] font-semibold py-2.5 px-4 text-xs inline-flex items-center justify-center gap-2 transition"
              >
                <Zap className="w-4 h-4" />
                {loading ? "Injecting Fault & Re-solving…" : "INJECT FAULT"}
              </button>
            </div>
          </div>
        </SectionCard>

        {error && <ErrorBanner message={error} />}

        {result && (
          <div className="space-y-6">
            {/* Before vs After KPIs */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <MetricCard
                label="BEFORE: Mid Result"
                value={formatNumber(result.before.total.mid)}
                subtext={`${result.before.creators.length} creators · ${formatINR(result.before.spent)}`}
              />
              <MetricCard
                label="AFTER: Mid Result"
                value={formatNumber(result.after.total.mid)}
                subtext={`${result.after.creators.length} creators · ${formatINR(result.after.spent)}`}
                accent={result.after.total.mid < result.before.total.mid ? "warning" : "success"}
              />
              <MetricCard
                label="Result Delta"
                value={`${result.after.total.mid - result.before.total.mid >= 0 ? "+" : ""}${formatNumber(
                  result.after.total.mid - result.before.total.mid
                )}`}
                subtext="Post-fault MILP reallocation"
                accent={result.after.total.mid < result.before.total.mid ? "danger" : "success"}
              />
              <MetricCard
                label="Creators Reallocated"
                value={String(result.changes.length)}
                subtext={`Fault injected on ${shortCreatorId(faultCid)}`}
                accent="violet"
              />
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <SectionCard
                title="Before vs After Campaign Range"
                subtitle="Correlated 80% prediction interval impact after fault injection."
              >
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={comparisonData}>
                      <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                      <XAxis dataKey="metric" tick={{ fill: "#A1A2B0", fontSize: 11 }} />
                      <YAxis tick={{ fill: "#A1A2B0", fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#20212B",
                          border: "1px solid rgba(255,255,255,0.12)",
                          borderRadius: "10px",
                          fontSize: "12px",
                        }}
                      />
                      <Bar dataKey="Before" fill="#829EFF" radius={[6, 6, 0, 0]} />
                      <Bar dataKey="After" fill="#F16F7E" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </SectionCard>

              <SectionCard
                title="Allocation Changes"
                subtitle="Exact post-count adjustments made by the MILP optimizer."
              >
                <div className="space-y-2 max-h-64 overflow-y-auto">
                  {result.changes.length === 0 ? (
                    <div className="text-xs text-[#737585]">No creator allocations changed.</div>
                  ) : (
                    result.changes.map((c) => (
                      <div
                        key={c.creator_id}
                        className="rounded-xl bg-[#101116] border border-white/[0.06] px-3 py-2.5 text-xs flex items-center justify-between"
                      >
                        <span className="font-medium text-[#F3F3F7]">
                          {c.display_name || shortCreatorId(c.creator_id)}
                        </span>
                        <span
                          className={`font-mono font-semibold ${
                            c.after_posts < c.before_posts ? "text-[#F16F7E]" : "text-[#4BCBA5]"
                          }`}
                        >
                          {c.before_posts} posts → {c.after_posts} posts
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </SectionCard>
            </div>
          </div>
        )}

        {history.length > 0 && (
          <SectionCard
            title="Session Stress-Test Log"
            subtitle="Session-only history (not persisted to disk)."
            action={<AlertOctagon className="w-4 h-4 text-[#737585]" />}
          >
            <div className="space-y-2 text-xs">
              {history.map((h, i) => (
                <div
                  key={i}
                  className="rounded-xl bg-[#101116] border border-white/[0.06] px-3 py-2 flex flex-wrap items-center justify-between gap-2"
                >
                  <span className="font-mono text-[#737585]">{h.timestamp}</span>
                  <span className="font-mono text-[#F16F7E]">
                    {h.faultType.toUpperCase()} on {shortCreatorId(h.creatorId)}
                  </span>
                  <span className="tabular-nums text-[#A1A2B0]">
                    Mid {formatNumber(h.beforeMid)} → {formatNumber(h.afterMid)} ({h.changesCount} changes)
                  </span>
                </div>
              ))}
            </div>
          </SectionCard>
        )}

        {!result && (
          <div className="rounded-2xl bg-[#191A22] border border-white/[0.08] p-8 text-center text-xs text-[#A1A2B0] flex flex-col items-center gap-2">
            <ShieldAlert className="w-6 h-6 text-[#F1B866]" />
            Select a fault family and creator above, then click <strong className="text-[#F3F3F7]">INJECT FAULT</strong> to run a live before/after stress test.
          </div>
        )}
      </div>
    </AppShell>
  );
}
