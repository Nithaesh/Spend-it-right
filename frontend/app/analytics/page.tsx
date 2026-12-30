"use client";

import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ChevronDown, ChevronUp } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ErrorBanner, MetricCard, SectionCard } from "@/components/common/UiPrimitives";
import { fetchScoreboards } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import type { ScoreboardsResponse } from "@/types/campaign";

export default function AnalyticsPage() {
  const [data, setData] = useState<ScoreboardsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [methodOpen, setMethodOpen] = useState(false);

  useEffect(() => {
    fetchScoreboards()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load analytics."));
  }, []);

  return (
    <AppShell
      title="Model Analytics & Offline Evaluation"
      subtitle="Walk-forward backtests and final temporal test metrics (historical evaluation, not guaranteed live returns)."
    >
      <div className="space-y-6 pb-12">
        {error && <ErrorBanner message={error} />}

        {!data && !error && (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            {[1, 2, 3, 4].map((k) => (
              <div key={k} className="h-28 rounded-2xl bg-[#191A22] border border-white/[0.08] animate-pulse" />
            ))}
          </div>
        )}

        {data && (
          <>
            {/* Top Evaluation Summary */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <MetricCard
                label="Trend Scout (5-Date Backtest)"
                value="4.60 / 10"
                subtext="vs 1.00/10 last-month · 2.00/10 random"
                accent="violet"
              />
              <MetricCard
                label="Influencer Intel (Final Test)"
                value="0.8820 MAE"
                subtext={`Bootstrap +${data.ml_bootstrap.mean_mae_improvement?.toFixed(4)} (${data.ml_bootstrap.clear_win ? "Clear win" : "Inconclusive"})`}
                accent="success"
              />
              <MetricCard
                label="Campaign Auditor (20 Draws)"
                value="7.95–8.10 / 10"
                subtext="vs 2.00–2.70/10 jump baseline (pool 285)"
                accent="warning"
              />
              <MetricCard
                label="Budget Planner (5-Date Lift)"
                value="+17.9%"
                subtext={`vs most-followed · 20% fault saved +${formatNumber(data.auditor_removal_20pct.saved_results)}`}
                accent="success"
              />
            </div>

            {/* Planner & Trend Charts */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
              <SectionCard
                title="Budget Planner 5-Date Walk-Forward Backtest"
                subtitle="Actual 28-day results at ₹10,00,000: Full System vs Most-Followed Baseline."
              >
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.planner_5date}>
                      <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                      <XAxis dataKey="date" tick={{ fill: "#A1A2B0", fontSize: 11 }} />
                      <YAxis
                        tick={{ fill: "#A1A2B0", fontSize: 11 }}
                        tickFormatter={(v) => `${Math.round(v / 1000)}k`}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#20212B",
                          border: "1px solid rgba(255,255,255,0.12)",
                          borderRadius: "10px",
                          fontSize: "12px",
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: "11px" }} />
                      <Bar dataKey="full" name="Full System" fill="#9885FF" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="most_followed" name="Most-Followed" fill="#4BCBA5" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </SectionCard>

              <SectionCard
                title="Trend Scout 5-Date Hit Rate"
                subtitle="Top-10 predicted topics inside the actual fastest-growing 20%."
              >
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.trend_5date}>
                      <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                      <XAxis dataKey="date" tick={{ fill: "#A1A2B0", fontSize: 11 }} />
                      <YAxis tick={{ fill: "#A1A2B0", fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#20212B",
                          border: "1px solid rgba(255,255,255,0.12)",
                          borderRadius: "10px",
                          fontSize: "12px",
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: "11px" }} />
                      <Bar dataKey="model_hits" name="Trend Scout" fill="#829EFF" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="baseline_hits" name="Last-Month Baseline" fill="#F1B866" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </SectionCard>
            </div>

            {/* Influencer Intel & Campaign Auditor Tables */}
            <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
              <SectionCard
                title="Influencer Intel — Final Temporal Test (n = 21,532)"
                subtitle="Conformalized quantile regression coverage (target 75%–85%) and log-error."
              >
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[#737585] border-b border-white/[0.08]">
                      <tr>
                        <th className="py-2 pr-3">Slice</th>
                        <th className="py-2 px-3">Posts</th>
                        <th className="py-2 px-3">MAE</th>
                        <th className="py-2 px-3">Coverage</th>
                        <th className="py-2 pl-3">Width</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06] tabular-nums">
                      {data.ml_final_test.map((r) => (
                        <tr key={r.label}>
                          <td className="py-2.5 pr-3 text-[#F3F3F7]">{r.label}</td>
                          <td className="py-2.5 px-3 text-[#A1A2B0]">{formatNumber(r.n_posts)}</td>
                          <td className="py-2.5 px-3 font-mono text-[#829EFF]">{r.mae.toFixed(4)}</td>
                          <td className="py-2.5 px-3 font-mono text-[#4BCBA5]">
                            {(r.coverage * 100).toFixed(1)}%
                          </td>
                          <td className="py-2.5 pl-3 font-mono text-[#A1A2B0]">{r.mean_width.toFixed(3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </SectionCard>

              <SectionCard
                title="Campaign Auditor — 20 Held-Out Evaluation Draws (pool = 285)"
                subtitle="Faults caught out of 10 altered creators vs consecutive-jump baseline."
              >
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[#737585] border-b border-white/[0.08]">
                      <tr>
                        <th className="py-2 pr-3">Gap / Replacement Mode</th>
                        <th className="py-2 px-3">Auditor</th>
                        <th className="py-2 px-3">Baseline</th>
                        <th className="py-2 pl-3">Lift</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06] tabular-nums">
                      {data.audit_20_draws.map((r, i) => (
                        <tr key={i}>
                          <td className="py-2.5 pr-3 text-[#F3F3F7]">
                            {r.gap_mode} / {r.replace_mode}
                          </td>
                          <td className="py-2.5 px-3 font-mono text-[#4BCBA5]">
                            {r.auditor_avg.total.toFixed(2)} / 10
                          </td>
                          <td className="py-2.5 px-3 font-mono text-[#A1A2B0]">
                            {r.jump_baseline_avg.total.toFixed(2)} / 10
                          </td>
                          <td className="py-2.5 pl-3 font-mono text-[#B99AFB]">+{r.improvement.toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </SectionCard>
            </div>

            {/* Methodology & Dataset Metadata */}
            <SectionCard
              title="Methodology & Leakage-Free Validation"
              subtitle="Dataset: 1,073 creators · 159,804 posts · 72 niche topics · 89 unseen holdout · 2025-10-03 to 2026-12-28 (collected 2026-12-27)."
              action={
                <button
                  type="button"
                  onClick={() => setMethodOpen(!methodOpen)}
                  className="inline-flex items-center gap-1 text-xs text-[#9885FF]"
                >
                  {methodOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                  {methodOpen ? "Hide details" : "Inspect methodology"}
                </button>
              }
            >
              {methodOpen && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs text-[#A1A2B0] leading-relaxed">
                  <div className="rounded-xl bg-[#101116] border border-white/[0.06] p-4 space-y-1.5">
                    <div className="font-semibold text-[#F3F3F7]">Leakage Guards</div>
                    <p>• Seven-day guard: only posts published ≤ as_of − 7 days are visible.</p>
                    <p>• Zero follower features in Influencer Intel or Campaign Auditor ML models.</p>
                    <p>• Planning model excludes future captions unavailable at campaign decision time.</p>
                  </div>
                  <div className="rounded-xl bg-[#101116] border border-white/[0.06] p-4 space-y-1.5">
                    <div className="font-semibold text-[#F3F3F7]">Uncertainty &amp; Unseen Evaluation</div>
                    <p>• 89 unseen creators held out from all training and tuning splits.</p>
                    <p>• Conformalized Quantile Regression (CQR) calibrated on tuning slice.</p>
                    <p>• Correlated 5,000-run Monte Carlo simulation for campaign-level 80% intervals.</p>
                  </div>
                </div>
              )}
            </SectionCard>
          </>
        )}
      </div>
    </AppShell>
  );
}
