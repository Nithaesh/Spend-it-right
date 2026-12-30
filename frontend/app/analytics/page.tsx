"use client";

import { useEffect, useState } from "react";
import { fetchScoreboards } from "@/lib/api";

export default function AnalyticsPage() {
  const [data, setData] = useState<{
    trend_5date: Array<{ date: string; eligible: number; top_k: number; model_hits: number; baseline_hits: number; random_expected: number }>;
    planner_5date: Array<{ date: string; full: number; most_followed: number; planner_baseline: number; no_audit: number }>;
    auditor_removal_20pct: { n_altered: number; with_auditor: number; without_auditor: number; saved_results: number };
    ml_final_test: Array<{ label: string; n_posts: number; mae: number; coverage: number; mean_width: number }>;
    ml_bootstrap: { mean_mae_improvement: number; ci_95_low: number; ci_95_high: number; clear_win: boolean };
    audit_20_draws: Array<{ gap_mode: string; replace_mode: string; auditor_avg: { total: number }; jump_baseline_avg: { total: number }; improvement: number }>;
  } | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    fetchScoreboards().then(setData).catch((e) => setErr(e.message));
  }, []);

  if (err) return <div className="text-rose-400 text-sm">Error: {err}</div>;
  if (!data) return <div className="text-slate-400 text-sm">Loading 5-date backtests and model scoreboards...</div>;

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-bold text-white">Model Performance &amp; 5-Date Backtest Dashboard</h1>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <h2 className="text-sm font-semibold text-emerald-300">Planner 5-Date Spending Backtest (₹10,00,000)</h2>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr><th className="py-2">Date</th><th>Full System</th><th>Most-Followed</th><th>Baseline</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {data.planner_5date.map((r) => (
                <tr key={r.date}>
                  <td className="py-2 font-mono">{r.date}</td>
                  <td className="font-semibold text-emerald-400">{r.full.toLocaleString()}</td>
                  <td className="text-slate-400">{r.most_followed.toLocaleString()}</td>
                  <td className="text-slate-300">{r.planner_baseline.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <h2 className="text-sm font-semibold text-amber-300">Auditor 20%-Fault Removal Test &amp; 20-Draw Eval</h2>
          <div className="rounded bg-slate-950/70 p-3 border border-slate-800 text-xs space-y-1">
            <div>Altered creators: <span className="font-semibold">{data.auditor_removal_20pct.n_altered}</span></div>
            <div>With Auditor: <span className="text-emerald-400 font-semibold">{data.auditor_removal_20pct.with_auditor.toLocaleString()}</span></div>
            <div>Without Auditor: <span className="text-rose-400 font-semibold">{data.auditor_removal_20pct.without_auditor.toLocaleString()}</span></div>
            <div>Saved by Auditor: <span className="text-emerald-300 font-bold">+{data.auditor_removal_20pct.saved_results.toLocaleString()}</span></div>
          </div>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr><th className="py-1.5">Mode</th><th>Auditor</th><th>Baseline</th><th>Lift</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {data.audit_20_draws.map((r, i) => (
                <tr key={i}>
                  <td className="py-1.5">{r.gap_mode} / {r.replace_mode}</td>
                  <td className="text-emerald-400 font-semibold">{r.auditor_avg.total}/10</td>
                  <td className="text-slate-400">{r.jump_baseline_avg.total}/10</td>
                  <td className="text-emerald-300">+{r.improvement}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <h2 className="text-sm font-semibold text-sky-300">Influencer Intel (LightGBM + CQR Final Test)</h2>
          <div className="text-xs text-slate-300">
            Bootstrap MAE lift: <span className="text-emerald-400 font-semibold">+{data.ml_bootstrap.mean_mae_improvement?.toFixed(3)}</span> (95% CI [{data.ml_bootstrap.ci_95_low?.toFixed(3)}, {data.ml_bootstrap.ci_95_high?.toFixed(3)}])
          </div>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr><th className="py-1.5">Slice</th><th>MAE</th><th>Coverage</th><th>Width</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {data.ml_final_test.map((r) => (
                <tr key={r.label}>
                  <td className="py-1.5">{r.label}</td>
                  <td>{r.mae.toFixed(3)}</td>
                  <td>{(r.coverage * 100).toFixed(1)}%</td>
                  <td>{r.mean_width.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <h2 className="text-sm font-semibold text-purple-300">Trend Scout 5-Date Backtest</h2>
          <table className="w-full text-xs text-left">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr><th className="py-1.5">Date</th><th>Model Hits</th><th>Baseline</th><th>Random</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {data.trend_5date.map((r) => (
                <tr key={r.date}>
                  <td className="py-1.5 font-mono">{r.date}</td>
                  <td className="text-emerald-400 font-semibold">{r.model_hits}/{r.top_k}</td>
                  <td className="text-slate-400">{r.baseline_hits}/{r.top_k}</td>
                  <td className="text-slate-400">{r.random_expected}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
