"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  GitBranch,
  Mic,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ConfirmDialog, ErrorBanner } from "@/components/common/UiPrimitives";
import { AgentTeamGrid } from "@/components/agents/AgentTeamGrid";
import { PlanCharts } from "@/components/charts/PlanCharts";
import { CreatorAllocationTable } from "@/components/tables/CreatorAllocationTable";
import { AskCopilotDrawer } from "@/components/results/AskCopilotDrawer";
import { approvePlan, askCopilot, fetchDefaultBrief, generatePlan, parseBrief } from "@/lib/api";
import { formatCompact, formatINR, formatNumber, riskMeta } from "@/lib/format";
import type {
  BriefData,
  LedgerSummary,
  Limits,
  LlmTelemetry,
  PlanResponse,
  Toggles,
  TrendTopic,
} from "@/types/campaign";

export default function CampaignWorkspacePage() {
  const [activeTab, setActiveTab] = useState<"overview" | "allocation" | "risk">("overview");
  const [watchlistFilter, setWatchlistFilter] = useState<"backed" | "skipped">("backed");

  const [briefText, setBriefText] = useState("");
  const [parsedBrief, setParsedBrief] = useState<BriefData | undefined>(undefined);
  const [budget, setBudget] = useState<number>(1_000_000);
  const [showBriefEditor, setShowBriefEditor] = useState(false);

  const [toggles, setToggles] = useState<Toggles>({
    use_trend: true,
    use_audit: true,
    use_intel: true,
    use_live_llm: true,
  });
  const [limits, setLimits] = useState<Limits>({
    min_creators: 4,
    max_mega: 2,
    max_posts: 3,
    max_share: 0.35,
  });

  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [ledger, setLedger] = useState<LedgerSummary | null>(null);
  const [llmTel, setLlmTel] = useState<LlmTelemetry | null>(null);
  const [trendTopics, setTrendTopics] = useState<TrendTopic[]>([]);

  const [inlineAsk, setInlineAsk] = useState("");
  const [inlineReply, setInlineReply] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [parsing, setParsing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchDefaultBrief()
      .then((res) => {
        setParsedBrief(res.brief);
        setBudget(res.brief.budget);
        setBriefText(
          `${res.brief.brand}\n${res.brief.goal}\nTopics: ${res.brief.topics.join(", ")}\nAvoid: ${res.brief.avoid.join(", ")}`
        );
        setTrendTopics(res.trend_topics || []);
      })
      .catch(() => {});
  }, []);

  async function handleParseBrief() {
    setError(null);
    setParsing(true);
    try {
      const res = await parseBrief(briefText, budget);
      setParsedBrief(res.brief);
      setBudget(res.brief.budget);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to parse brief.");
    } finally {
      setParsing(false);
    }
  }

  async function handleGenerate(overrideBudget?: number) {
    const targetBudget = overrideBudget ?? budget;
    if (!Number.isFinite(targetBudget) || targetBudget <= 0) {
      setError("Budget must be a positive number of rupees.");
      return;
    }
    setError(null);
    setGenerating(true);
    try {
      const res = await generatePlan({ budget: targetBudget, brief: parsedBrief, toggles, limits });
      setPlan(res.plan);
      setLedger(res.ledger);
      setLlmTel(res.llm_telemetry);
      if (typeof window !== "undefined") {
        sessionStorage.setItem("sir_last_budget", String(targetBudget));
        sessionStorage.setItem("sir_last_toggles", JSON.stringify(toggles));
        sessionStorage.setItem("sir_last_limits", JSON.stringify(limits));
        if (parsedBrief) sessionStorage.setItem("sir_last_brief", JSON.stringify(parsedBrief));
        if (res.plan.creators.length > 0) {
          sessionStorage.setItem("sir_plan_creators", JSON.stringify(res.plan.creators.map((c) => c.creator_id)));
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Optimization failed.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleInlineAsk(e: React.FormEvent) {
    e.preventDefault();
    if (!plan || !inlineAsk.trim()) return;
    setError(null);
    try {
      const res = await askCopilot({ question: inlineAsk, plan, toggles, limits });
      setInlineReply(res.answer);
      if (res.suggested_budget) {
        setBudget(res.suggested_budget);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ask failed.");
    }
  }

  async function handleApprove() {
    if (!plan) return;
    setApproving(true);
    try {
      const res = await approvePlan(plan);
      setPlan(res.plan);
      setConfirmOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setApproving(false);
    }
  }

  return (
    <AppShell
      title="Welcome, Campaign Lead"
      subtitle="Here's your AI-optimized influencer investment overview."
    >
      <div className="space-y-6 pb-20">
        {/* Top Helios Pill Bar + Inline Ask */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="inline-flex items-center gap-1.5 p-1 rounded-full bg-[#14101A] border border-white/[0.08]">
            {(
              [
                ["overview", "Overview"],
                ["allocation", "Allocation"],
                ["risk", "Risk & Agents"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                className={`px-4 py-1.5 rounded-full text-xs font-medium transition ${
                  activeTab === key
                    ? "bg-gradient-to-r from-[#5D497A]/80 to-[#382C4C]/80 text-[#F5F2FA] border border-[#D6BAFF]/25"
                    : "text-[#9E97AC] hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <form onSubmit={handleInlineAsk} className="w-full sm:w-80 relative">
            <Mic className="w-3.5 h-3.5 text-[#D6BAFF] absolute left-4 top-3" />
            <input
              value={inlineAsk}
              onChange={(e) => setInlineAsk(e.target.value)}
              placeholder={plan ? "Ask spendit.ai anything…" : "Generate a plan first to ask…"}
              disabled={!plan}
              className="w-full rounded-full bg-[#14101A] border border-white/[0.08] pl-10 pr-4 py-2 text-xs text-[#F5F2FA] placeholder:text-[#7A7389] focus:outline-none focus:border-[#D6BAFF]/50 disabled:opacity-50"
            />
          </form>
        </div>

        {inlineReply && (
          <div className="rounded-2xl bg-[#1D1726] border border-[#D6BAFF]/25 px-4 py-3 text-xs text-[#F5F2FA] flex items-center justify-between gap-3">
            <span>{inlineReply}</span>
            <button onClick={() => setInlineReply(null)} className="text-[#9E97AC] hover:text-white text-[11px]">
              Dismiss
            </button>
          </div>
        )}

        {error && <ErrorBanner message={error} />}

        {/* Collapsible Brief & Budget Editor */}
        <div className="rounded-3xl bg-[#14101A] border border-white/[0.08] p-4 sm:p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-xs font-medium text-[#D6BAFF]">
                {parsedBrief?.brand || "Campaign Brief"}
              </span>
              <span className="text-xs text-[#7A7389]">·</span>
              <span className="text-xs text-[#9E97AC] font-mono tabular-nums">
                Budget: {formatINR(budget)}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setShowBriefEditor(!showBriefEditor)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#1E1828] border border-white/[0.08] text-xs text-[#F5F2FA] hover:border-[#D6BAFF]/40 transition"
            >
              <SlidersHorizontal className="w-3.5 h-3.5 text-[#D6BAFF]" />
              Edit Brief &amp; Limits
              {showBriefEditor ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          </div>

          {showBriefEditor && (
            <div className="pt-3 border-t border-white/[0.06] grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
              <div className="lg:col-span-6">
                <label className="block text-[11px] text-[#9E97AC] mb-1">Plain-English Campaign Brief</label>
                <textarea
                  rows={2}
                  value={briefText}
                  onChange={(e) => setBriefText(e.target.value)}
                  className="w-full rounded-2xl bg-[#0B090E] border border-white/[0.08] px-3 py-2 text-xs text-[#F5F2FA] focus:outline-none focus:border-[#D6BAFF]"
                />
              </div>
              <div className="lg:col-span-2">
                <label className="block text-[11px] text-[#9E97AC] mb-1">Budget (INR)</label>
                <input
                  type="number"
                  min={20000}
                  step={50000}
                  value={budget}
                  onChange={(e) => setBudget(Number(e.target.value))}
                  className="w-full rounded-2xl bg-[#0B090E] border border-white/[0.08] px-3 py-2 text-xs font-mono tabular-nums text-[#F5F2FA]"
                />
              </div>
              <div className="lg:col-span-2">
                <label className="block text-[11px] text-[#9E97AC] mb-1">Max 1M+ / Min Creators</label>
                <div className="flex gap-2">
                  <input
                    type="number"
                    min={0}
                    max={10}
                    value={limits.max_mega}
                    onChange={(e) => setLimits({ ...limits, max_mega: Number(e.target.value) })}
                    className="w-1/2 rounded-2xl bg-[#0B090E] border border-white/[0.08] px-2.5 py-2 text-xs font-mono"
                  />
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={limits.min_creators}
                    onChange={(e) => setLimits({ ...limits, min_creators: Number(e.target.value) })}
                    className="w-1/2 rounded-2xl bg-[#0B090E] border border-white/[0.08] px-2.5 py-2 text-xs font-mono"
                  />
                </div>
              </div>
              <div className="lg:col-span-2 flex gap-2">
                <button
                  type="button"
                  onClick={handleParseBrief}
                  disabled={parsing}
                  className="w-1/2 rounded-full bg-[#1E1828] border border-white/[0.08] py-2 text-xs text-[#F5F2FA]"
                >
                  {parsing ? "…" : "Parse"}
                </button>
                <button
                  type="button"
                  onClick={() => handleGenerate()}
                  disabled={generating}
                  className="w-1/2 rounded-full bg-[#D6BAFF] text-[#0B090E] font-semibold py-2 text-xs"
                >
                  {generating ? "…" : "Run"}
                </button>
              </div>
            </div>
          )}
        </div>

        {/* HELIOS 3-COLUMN BENTO GRID */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Left Column: Total Allocated + Plum Glow "Decisions Powered by Data" */}
          <div className="lg:col-span-4 space-y-5">
            <div className="rounded-3xl bg-[#14101A] border border-white/[0.08] p-6 space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-sm text-[#9E97AC]">Total Allocated</span>
                <span className="px-3 py-1 rounded-full bg-[#1E1828] border border-white/[0.08] text-xs font-mono text-[#F5F2FA] tabular-nums">
                  {plan ? `${plan.creators.length} creators` : "Ready"}
                </span>
              </div>
              <div className="text-3xl sm:text-4xl font-semibold tracking-tight tabular-nums text-[#F5F2FA]">
                {plan ? formatINR(plan.spent) : formatINR(budget)}
              </div>
              <div className="text-xs text-[#9E97AC] tabular-nums">
                {plan
                  ? `${formatINR(plan.remaining)} remaining · Expected ${formatNumber(plan.total.mid)} (80%: ${formatNumber(plan.total.low)}–${formatNumber(plan.total.high)})`
                  : "Click Optimize Campaign below to run all 4 AI/ML agents."}
              </div>
            </div>

            <div className="relative rounded-3xl bg-[#14101A] border border-[#D6BAFF]/20 p-6 overflow-hidden text-center space-y-4">
              <div
                aria-hidden="true"
                className="pointer-events-none absolute -bottom-16 left-1/2 -translate-x-1/2 w-64 h-40 rounded-full bg-[#B99AFB]/30 blur-3xl"
              />
              <div className="relative space-y-2">
                <h2 className="text-lg font-semibold text-[#F5F2FA]">Decisions Powered by Data</h2>
                <p className="text-xs text-[#9E97AC] leading-relaxed">
                  Move beyond guesswork with LightGBM predictions, CQR uncertainty bounds, and PuLP MILP allocation.
                </p>
              </div>
              <button
                type="button"
                onClick={() => handleGenerate()}
                disabled={generating}
                className="relative inline-flex items-center gap-2 px-6 py-2.5 rounded-full bg-gradient-to-r from-[#C8A8FF] to-[#9E82E8] text-[#0B090E] text-xs font-semibold shadow-[0_6px_24px_rgba(185,154,251,0.35)] hover:opacity-95 disabled:opacity-50 transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {generating ? "Optimizing Plan…" : plan ? "Re-run AI Insights" : "Explore AI Insights"}
              </button>
              {llmTel && (
                <div className="relative text-[11px] font-mono text-[#9E97AC]">
                  Mode: {llmTel.mode} · Runtime {(plan?.runtime_seconds ?? 0).toFixed(2)}s
                </div>
              )}
            </div>
          </div>

          {/* Middle Column: Creator Watchlist (Backed vs Skipped) */}
          <div className="lg:col-span-4 rounded-3xl bg-[#14101A] border border-white/[0.08] p-6 flex flex-col">
            <div className="flex items-center justify-between gap-2 mb-4">
              <h2 className="text-base font-semibold text-[#F5F2FA]">Creator Watchlist</h2>
              <div className="inline-flex rounded-full bg-[#0B090E] p-0.5 border border-white/[0.08] text-[11px]">
                <button
                  type="button"
                  onClick={() => setWatchlistFilter("backed")}
                  className={`px-3 py-1 rounded-full transition ${
                    watchlistFilter === "backed" ? "bg-[#F5F2FA] text-[#0B090E] font-medium" : "text-[#9E97AC]"
                  }`}
                >
                  Backed
                </button>
                <button
                  type="button"
                  onClick={() => setWatchlistFilter("skipped")}
                  className={`px-3 py-1 rounded-full transition ${
                    watchlistFilter === "skipped" ? "bg-[#F5F2FA] text-[#0B090E] font-medium" : "text-[#9E97AC]"
                  }`}
                >
                  Skipped
                </button>
              </div>
            </div>

            <div className="space-y-3 flex-1">
              {!plan ? (
                <div className="h-full flex items-center justify-center text-xs text-[#7A7389] py-12">
                  Run AI Insights to populate creator rankings.
                </div>
              ) : watchlistFilter === "backed" ? (
                plan.creators.slice(0, 5).map((c) => {
                  const rm = riskMeta(c.audit_risk);
                  return (
                    <div
                      key={c.creator_id}
                      className="flex items-center justify-between gap-3 py-2 border-b border-white/[0.05] last:border-none"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-8 h-8 rounded-full bg-[#211B2B] border border-white/[0.08] flex items-center justify-center text-[11px] font-mono text-[#D6BAFF] shrink-0">
                          {(c.niche || "CR").slice(0, 2).toUpperCase()}
                        </div>
                        <div className="min-w-0">
                          <div className="text-xs font-medium text-[#F5F2FA] truncate">
                            {c.display_name}
                          </div>
                          <div className="text-[11px] text-[#7A7389]">
                            {formatCompact(c.followers)} followers · {c.posts} post{c.posts > 1 ? "s" : ""}
                          </div>
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="text-xs font-semibold tabular-nums text-[#F5F2FA]">
                          {formatINR(c.amount)}
                        </div>
                        <div
                          className={`text-[11px] tabular-nums ${
                            rm.tone === "danger"
                              ? "text-[#F16F7E]"
                              : rm.tone === "warning"
                              ? "text-[#F1B866]"
                              : "text-[#4BCBA5]"
                          }`}
                        >
                          +{formatNumber(c.expected)} est.
                        </div>
                      </div>
                    </div>
                  );
                })
              ) : (
                plan.rejected.slice(0, 5).map((r) => (
                  <div
                    key={r.creator_id}
                    className="flex items-center justify-between gap-3 py-2 border-b border-white/[0.05] last:border-none"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-[#F1B866] truncate">{r.display_name}</div>
                      <div className="text-[11px] text-[#7A7389] truncate">{r.why}</div>
                    </div>
                    <div className="text-xs font-mono text-[#9E97AC] shrink-0">
                      {formatINR(r.price_per_post)}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Right Column: 2x2 Top Backed Portfolio Grid */}
          <div id="portfolio" className="lg:col-span-4 rounded-3xl bg-[#14101A] border border-white/[0.08] p-6 flex flex-col">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-base font-semibold text-[#F5F2FA]">Top Portfolio Picks</h2>
              <button
                type="button"
                onClick={() => setActiveTab("allocation")}
                className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-[#1E1828] border border-white/[0.08] text-[11px] text-[#F5F2FA] hover:border-[#D6BAFF]/40"
              >
                See all <ArrowUpRight className="w-3 h-3" />
              </button>
            </div>

            {!plan ? (
              <div className="flex-1 flex items-center justify-center text-xs text-[#7A7389] py-12">
                Top 4 backed creators will appear here.
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 flex-1">
                {plan.creators.slice(0, 4).map((c) => (
                  <div
                    key={c.creator_id}
                    className="rounded-2xl bg-[#1B1624] border border-white/[0.07] p-3.5 flex flex-col justify-between"
                  >
                    <div>
                      <div className="text-sm font-semibold tabular-nums text-[#F5F2FA]">
                        {formatINR(c.amount)}
                      </div>
                      <div className="text-[11px] text-[#4BCBA5] tabular-nums mt-0.5">
                        +{formatNumber(c.expected)} ({Math.round((c.publish_chance[0] ?? 0.9) * 100)}%)
                      </div>
                    </div>
                    <div className="mt-4 pt-2 border-t border-white/[0.06] flex items-center justify-between text-[11px]">
                      <span className="text-[#D6BAFF] truncate max-w-[95px]">{c.niche || "Creator"}</span>
                      <span className="text-[#7A7389] font-mono">Posts {c.posts}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Full-Width Performance Chart */}
        {plan && <PlanCharts plan={plan} />}

        {/* Tabbed Deep-Dive Sections */}
        {plan && activeTab === "allocation" && <CreatorAllocationTable creators={plan.creators} />}

        {activeTab === "risk" && (
          <div className="space-y-6">
            <AgentTeamGrid
              toggles={toggles}
              onToggle={(key) => setToggles((prev) => ({ ...prev, [key]: !prev[key] }))}
              running={generating}
              hasPlan={!!plan}
            />
            {plan && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                <div className="rounded-3xl bg-[#14101A] border border-white/[0.08] p-6 space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-[#F5F2FA]">Flip Points (Sensitivity)</h3>
                    <GitBranch className="w-4 h-4 text-[#D6BAFF]" />
                  </div>
                  <div className="space-y-2 max-h-64 overflow-y-auto">
                    {plan.flip_points.map((f) => (
                      <div
                        key={f.creator_id}
                        className="rounded-xl bg-[#0B090E] border border-white/[0.06] px-3 py-2 text-xs flex justify-between gap-3"
                      >
                        <span className="text-[#F5F2FA] font-medium">{f.display_name}</span>
                        <span className="text-[#9E97AC]">{f.note}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-3xl bg-[#14101A] border border-white/[0.08] p-6 space-y-3">
                  <h3 className="text-sm font-semibold text-[#F5F2FA]">Disagreements &amp; Counterfactuals</h3>
                  {ledger && (
                    <div className="rounded-xl bg-[#1E1828] px-3 py-2 text-xs text-[#D6BAFF] flex justify-between">
                      <span>Ledger ({ledger.decisions_applied} decisions)</span>
                      <span className="font-mono">
                        Net {ledger.net_gain >= 0 ? "+" : ""}
                        {formatNumber(ledger.net_gain)}
                      </span>
                    </div>
                  )}
                  <div className="space-y-2">
                    {plan.what_would_change_it.map((w, i) => (
                      <div key={i} className="rounded-xl bg-[#0B090E] border border-white/[0.06] p-3 text-xs">
                        <div className="text-[#D6BAFF] font-medium">{w.trigger}</div>
                        <div className="text-[#9E97AC] mt-0.5">{w.effect}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Trending Topics & Final Approval */}
        {plan && (
          <div className="rounded-3xl bg-[#14101A] border border-[#D6BAFF]/25 p-5 flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="text-sm font-semibold text-[#F5F2FA]">
                Ready to lock this {formatINR(plan.spent)} allocation?
              </div>
              <div className="text-xs text-[#9E97AC]">
                Top rising topic: {trendTopics[0]?.topic.replace(/_/g, " ") || "Skincare"} ({trendTopics[0]?.growth || 1.8}x) · LLM cost ${Number(llmTel?.cost_usd || 0).toFixed(4)}
              </div>
            </div>
            <div className="flex items-center gap-3">
              <Link
                href="/stress-test"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#1E1828] border border-white/[0.08] text-xs font-medium text-[#F5F2FA]"
              >
                <ShieldAlert className="w-3.5 h-3.5 text-[#F1B866]" /> Break It Live
              </Link>
              {plan.approved ? (
                <span className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#4BCBA5]/15 text-[#4BCBA5] text-xs font-semibold">
                  <CheckCircle2 className="w-4 h-4" /> Approved
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => setConfirmOpen(true)}
                  className="px-5 py-2 rounded-full bg-gradient-to-r from-[#C8A8FF] to-[#9E82E8] text-[#0B090E] text-xs font-semibold"
                >
                  Approve Plan
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Approve Campaign Plan?"
        description={`This locks ${formatINR(plan?.spent)} across ${plan?.creators.length ?? 0} creators into outputs/plan.json.`}
        confirmLabel="Confirm Approval"
        onConfirm={handleApprove}
        onCancel={() => setConfirmOpen(false)}
        loading={approving}
      />

      <AskCopilotDrawer
        plan={plan}
        toggles={toggles}
        limits={limits}
        onApplyBudget={(newBudget) => {
          setBudget(newBudget);
          handleGenerate(newBudget);
        }}
      />
    </AppShell>
  );
}
