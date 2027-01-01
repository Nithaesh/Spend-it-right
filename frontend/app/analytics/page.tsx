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
import { AppNav } from "@/components/site/AppNav";
import { SiteFooter } from "@/components/site/SiteFooter";
import { Reveal } from "@/components/site/Reveal";
import { fetchScoreboards } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import type { ScoreboardsResponse } from "@/types/campaign";

const MONO = "var(--font-mono)";
const AXIS_TICK = { fill: "#8C93A3", fontSize: 11, fontFamily: MONO };
const GRID_STROKE = "rgba(242,244,248,0.07)";
const TOOLTIP_STYLE = {
  backgroundColor: "#111318",
  border: "1px solid #323744",
  borderRadius: "10px",
  fontSize: "12px",
  color: "#F2F4F8",
  boxShadow: "0 12px 32px rgba(0,0,0,0.5)",
};
const LEGEND_STYLE = { fontSize: "12px", color: "#8C93A3", fontFamily: MONO };

/** The big numbers, copied from the saved evaluation files. */
const HEADLINE_STATS = [
  {
    label: "Trend Scout, 5-date backtest",
    value: "4.60 / 10",
    sub: "vs 1.00/10 last-month · 2.00/10 random",
    tone: "text-grad-warm",
    dot: "bg-risk",
  },
  {
    label: "Influencer Intel, final test",
    value: "0.8820 MAE",
    sub: "", // filled from the live evaluation data below
    tone: "text-grad-accent",
    dot: "bg-accent",
  },
  {
    label: "Campaign Auditor, 20 draws",
    value: "7.95–8.10 / 10",
    sub: "vs 2.00–2.70/10 jump baseline (pool 285)",
    tone: "text-grad-ok",
    dot: "bg-ok",
  },
  {
    label: "Budget Planner, 5-date lift",
    value: "+51.7%",
    sub: "", // filled from the live evaluation data below
    tone: "text-grad-ok",
    dot: "bg-ok",
  },
];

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
              <p className="mt-1.5 max-w-[62ch] text-[13px] leading-relaxed text-muted">{subtitle}</p>
            )}
          </div>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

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
    <>
      <AppNav />
      <main id="main" className="pb-24">
        <div className="shell pt-10 sm:pt-14">
          {/* Page head */}
          <div className="ambient max-w-[820px]">
            <div className="flex items-center gap-2.5">
              <span className="dot-live h-1.5 w-1.5 rounded-full bg-accent text-accent" aria-hidden="true" />
              <span className="eyebrow">Model analysis</span>
            </div>
            <h1 className="display-lg mt-3 text-ink">
              Does it <span className="text-grad-accent text-grad-shine">actually work?</span>
            </h1>
            <p className="lead mt-4 max-w-[56ch] text-muted">
              Walk-forward backtests and final test metrics. These are historical results, not
              guaranteed live returns.
            </p>
          </div>

          <div className="mt-10 space-y-10">
            {error && (
              <div
                role="alert"
                className="rounded-[12px] border border-excluded/30 bg-excluded-soft px-4 py-3.5 text-[14px] leading-relaxed text-ink"
              >
                {error}
              </div>
            )}

            {!data && !error && (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-hidden="true">
                {[0, 1, 2, 3].map((k) => (
                  <div key={k} className="skeleton h-[150px] rounded-[16px] border border-line" />
                ))}
              </div>
            )}

            {data && (
              <>
                {/* Headline stats */}
                <section aria-label="Headline results">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    {HEADLINE_STATS.map((s, i) => {
                      const sub =
                        i === 1
                          ? `Bootstrap +${data.ml_bootstrap.mean_mae_improvement?.toFixed(4)} (${
                              data.ml_bootstrap.clear_win ? "Clear win" : "Inconclusive"
                            })`
                          : i === 3
                            ? `vs most-followed · 20% fault saved +${formatNumber(
                                data.auditor_removal_20pct.saved_results
                              )}`
                            : s.sub;
                      return (
                      <Reveal key={s.label} delay={i * 0.05}>
                        <div className="flex h-full flex-col justify-between rounded-[16px] border border-line bg-panel p-5">
                          <div className="flex items-center gap-2 text-[13px] text-muted">
                            <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${s.dot}`} aria-hidden="true" />
                            <span>{s.label}</span>
                          </div>
                          <div>
                            <div
                              className={`font-display num mt-4 text-[clamp(1.7rem,2.4vw,2.1rem)] leading-none font-semibold tracking-[-0.025em] ${s.tone}`}
                            >
                              {s.value}
                            </div>
                            <div className="num mt-2.5 text-[12px] leading-relaxed text-muted-2">
                              {sub}
                            </div>
                          </div>
                        </div>
                      </Reveal>
                      );
                    })}
                  </div>
                </section>

                {/* Planner & trend charts */}
                <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
                  <Reveal>
                    <Panel
                      title="Budget planner backtest"
                      subtitle="Actual 28-day results at ₹10,00,000, with agent outputs rebuilt at each date: full system, most-followed, and the same planner with all agents off."
                    >
                      <div className="h-72 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={data.planner_5date}>
                            <CartesianGrid stroke={GRID_STROKE} vertical={false} />
                            <XAxis dataKey="date" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                            <YAxis
                              tick={AXIS_TICK}
                              axisLine={false}
                              tickLine={false}
                              tickFormatter={(v) => `${Math.round(Number(v) / 1000)}k`}
                            />
                            <Tooltip
                              contentStyle={TOOLTIP_STYLE}
                              cursor={{ fill: "rgba(242,244,248,0.04)" }}
                            />
                            <Legend wrapperStyle={LEGEND_STYLE} iconType="circle" iconSize={8} />
                            <Bar
                              dataKey="full"
                              name="Full system"
                              fill="#4C7DFF"
                              radius={[4, 4, 0, 0]}
                              isAnimationActive={false}
                            />
                            <Bar
                              dataKey="most_followed"
                              name="Most-followed"
                              fill="#323744"
                              radius={[4, 4, 0, 0]}
                              isAnimationActive={false}
                            />
                            <Bar
                              dataKey="planner_baseline"
                              name="Planner baseline (no agents)"
                              fill="#8C93A3"
                              radius={[4, 4, 0, 0]}
                              isAnimationActive={false}
                            />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    </Panel>
                  </Reveal>

                  <Reveal delay={0.08}>
                    <Panel
                      title="Trend Scout hit rate"
                      subtitle="Top-10 predicted topics that landed in the actual fastest-growing 20%."
                    >
                      <div className="h-72 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={data.trend_5date}>
                            <CartesianGrid stroke={GRID_STROKE} vertical={false} />
                            <XAxis dataKey="date" tick={AXIS_TICK} axisLine={false} tickLine={false} />
                            <YAxis tick={AXIS_TICK} axisLine={false} tickLine={false} />
                            <Tooltip
                              contentStyle={TOOLTIP_STYLE}
                              cursor={{ fill: "rgba(242,244,248,0.04)" }}
                            />
                            <Legend wrapperStyle={LEGEND_STYLE} iconType="circle" iconSize={8} />
                            <Bar
                              dataKey="model_hits"
                              name="Trend Scout"
                              fill="#3DDC97"
                              radius={[4, 4, 0, 0]}
                              isAnimationActive={false}
                            />
                            <Bar
                              dataKey="baseline_hits"
                              name="Last-month baseline"
                              fill="#323744"
                              radius={[4, 4, 0, 0]}
                              isAnimationActive={false}
                            />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    </Panel>
                  </Reveal>
                </div>

                {/* Intel & auditor tables */}
                <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
                  <Reveal>
                    <Panel
                      title="Influencer Intel, final temporal test"
                      subtitle="n = 21,532 · conformalized quantile regression coverage (target 75%–85%) and log-error."
                      className="h-full"
                    >
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[520px] text-left text-[13px]">
                          <thead className="border-b border-line text-[12px] text-muted-2">
                            <tr>
                              <th className="py-2.5 pr-3 font-medium">Slice</th>
                              <th className="px-3 py-2.5 font-medium">Posts</th>
                              <th className="px-3 py-2.5 font-medium">MAE</th>
                              <th className="px-3 py-2.5 font-medium">Coverage</th>
                              <th className="py-2.5 pl-3 font-medium">Width</th>
                            </tr>
                          </thead>
                          <tbody className="num divide-y divide-line">
                            {data.ml_final_test.map((r) => (
                              <tr key={r.label} className="transition-colors hover:bg-panel-2/60">
                                <td className="py-3 pr-3 text-ink">{r.label}</td>
                                <td className="px-3 py-3 text-muted">{formatNumber(r.n_posts)}</td>
                                <td className="px-3 py-3 font-medium text-accent">{r.mae.toFixed(4)}</td>
                                <td className="px-3 py-3 font-medium text-ok">
                                  {(r.coverage * 100).toFixed(1)}%
                                </td>
                                <td className="py-3 pl-3 text-muted">{r.mean_width.toFixed(3)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </Panel>
                  </Reveal>

                  <Reveal delay={0.08}>
                    <Panel
                      title="Campaign Auditor, 20 held-out draws"
                      subtitle="Pool = 285 · faults caught out of 10 altered creators vs the consecutive-jump baseline."
                      className="h-full"
                    >
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[520px] text-left text-[13px]">
                          <thead className="border-b border-line text-[12px] text-muted-2">
                            <tr>
                              <th className="py-2.5 pr-3 font-medium">Gap / replacement mode</th>
                              <th className="px-3 py-2.5 font-medium">Auditor</th>
                              <th className="px-3 py-2.5 font-medium">Baseline</th>
                              <th className="py-2.5 pl-3 font-medium">Lift</th>
                            </tr>
                          </thead>
                          <tbody className="num divide-y divide-line">
                            {data.audit_20_draws.map((r, i) => (
                              <tr key={i} className="transition-colors hover:bg-panel-2/60">
                                <td className="py-3 pr-3 text-ink">
                                  {r.gap_mode} / {r.replace_mode}
                                </td>
                                <td className="px-3 py-3 font-medium text-ok">
                                  {r.auditor_avg.total.toFixed(2)} / 10
                                </td>
                                <td className="px-3 py-3 text-muted">
                                  {r.jump_baseline_avg.total.toFixed(2)} / 10
                                </td>
                                <td className="py-3 pl-3 font-medium text-accent">
                                  +{r.improvement.toFixed(2)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </Panel>
                  </Reveal>
                </div>

                {/* Methodology */}
                <Reveal>
                  <Panel
                    title="Methodology & leakage-free validation"
                    subtitle="Dataset: 1,073 creators · 159,804 posts · 72 niche topics · 89 unseen holdout · 2025-10-03 to 2026-12-28 (collected 2026-12-27)."
                    action={
                      <button
                        type="button"
                        onClick={() => setMethodOpen(!methodOpen)}
                        aria-expanded={methodOpen}
                        className="press inline-flex min-h-[40px] items-center gap-1.5 rounded-full border border-line px-4 text-[13px] font-medium text-ink hover:border-accent hover:text-accent"
                      >
                        {methodOpen ? (
                          <ChevronUp className="h-4 w-4" aria-hidden="true" />
                        ) : (
                          <ChevronDown className="h-4 w-4" aria-hidden="true" />
                        )}
                        {methodOpen ? "Hide details" : "Inspect methodology"}
                      </button>
                    }
                  >
                    {methodOpen && (
                      <div className="grid grid-cols-1 gap-4 text-[13px] leading-relaxed text-muted md:grid-cols-2">
                        <div className="space-y-2 rounded-[12px] border border-line bg-bg p-4">
                          <div className="font-display text-[15px] font-semibold text-ink">
                            Leakage guards
                          </div>
                          <p>Seven-day guard: only posts published at or before as_of − 7 days are visible.</p>
                          <p>Zero follower features in Influencer Intel or Campaign Auditor ML models.</p>
                          <p>Planning model excludes future captions that are unavailable at decision time.</p>
                        </div>
                        <div className="space-y-2 rounded-[12px] border border-line bg-bg p-4">
                          <div className="font-display text-[15px] font-semibold text-ink">
                            Uncertainty &amp; unseen evaluation
                          </div>
                          <p>89 unseen creators are held out from all training and tuning splits.</p>
                          <p>Conformalized Quantile Regression (CQR) is calibrated on the tuning slice.</p>
                          <p>Correlated 5,000-run Monte Carlo simulation gives campaign-level 80% ranges.</p>
                        </div>
                      </div>
                    )}
                    {!methodOpen && (
                      <p className="text-[13px] leading-relaxed text-muted-2">
                        Open the details to see the leakage guards and the uncertainty checks.
                      </p>
                    )}
                  </Panel>
                </Reveal>
              </>
            )}
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
