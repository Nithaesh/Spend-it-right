"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Cpu, MessageSquare, ShieldAlert, Sparkles, Zap } from "lucide-react";
import {
  approvePlan,
  askCopilot,
  BriefData,
  fetchDefaultBrief,
  fetchHealth,
  generatePlan,
  Limits,
  parseBrief,
  PlanResponse,
  runStressTest,
  Toggles,
} from "@/lib/api";

export default function WorkspacePage() {
  const [health, setHealth] = useState<{ is_mock_data: boolean; n_creators: number; n_posts: number; llm: { configured: boolean; model: string } } | null>(null);
  const [briefText, setBriefText] = useState("");
  const [parsedBrief, setParsedBrief] = useState<BriefData | undefined>(undefined);
  const [budget, setBudget] = useState(1_000_000);
  const [toggles, setToggles] = useState<Toggles>({ use_trend: true, use_audit: true, use_intel: true, use_live_llm: true });
  const [limits, setLimits] = useState<Limits>({ min_creators: 4, max_mega: 2, max_posts: 3, max_share: 0.35 });

  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [ledger, setLedger] = useState<Record<string, unknown> | null>(null);
  const [llmTel, setLlmTel] = useState<Record<string, unknown> | null>(null);
  const [trendTopics, setTrendTopics] = useState<Array<{ topic: string; past_posts: number; predicted_posts: number; growth: number; rank: number }>>([]);

  const [faultCid, setFaultCid] = useState("");
  const [faultType, setFaultType] = useState("spike");
  const [stressDiff, setStressDiff] = useState<Array<{ creator_id: string; before_posts: number; after_posts: number }> | null>(null);

  const [activeTab, setActiveTab] = useState<"flip" | "change" | "ledger" | "trends">("flip");
  const [question, setQuestion] = useState("");
  const [askReply, setAskReply] = useState<{ answer: string; suggested_budget?: number } | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([fetchHealth(), fetchDefaultBrief()])
      .then(([h, b]) => {
        setHealth(h);
        setParsedBrief(b.brief);
        setBudget(b.brief.budget);
        setBriefText(`${b.brief.brand}\n${b.brief.goal}\nTopics: ${b.brief.topics.join(", ")}\nAvoid: ${b.brief.avoid.join(", ")}`);
        setTrendTopics(b.trend_topics || []);
      })
      .catch((e) => setError(e.message));
  }, []);

  async function handleParseBrief() {
    setError(null);
    try {
      const res = await parseBrief(briefText, budget);
      setParsedBrief(res.brief);
      setBudget(res.brief.budget);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Failed to parse brief");
    }
  }

  async function handleGenerate(overrideBudget?: number) {
    setLoading(true);
    setError(null);
    setStressDiff(null);
    try {
      const b = overrideBudget ?? budget;
      const res = await generatePlan({ budget: b, brief: parsedBrief, toggles, limits });
      setPlan(res.plan);
      setLedger(res.ledger);
      setLlmTel(res.llm_telemetry);
      if (res.plan.creators.length > 0 && !faultCid) {
        setFaultCid(res.plan.creators[0].creator_id);
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Optimization failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleStressTest() {
    if (!faultCid) return;
    setLoading(true);
    setError(null);
    try {
      const res = await runStressTest({ budget, brief: parsedBrief, toggles, limits, fault_creator_id: faultCid, fault_type: faultType });
      setPlan(res.after);
      setStressDiff(res.changes);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Stress test failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleAsk(e: React.FormEvent) {
    e.preventDefault();
    if (!plan || !question.trim()) return;
    setError(null);
    try {
      const res = await askCopilot({ question, plan, toggles, limits });
      setAskReply(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Question failed");
    }
  }

  async function handleApprove() {
    if (!plan) return;
    const res = await approvePlan(plan);
    setPlan(res.plan);
  }

  return (
    <div className="space-y-6">
      {/* Status & Brief Bar */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs">
            {health && (
              <>
                <span className={`px-2.5 py-1 rounded-full font-medium ${health.is_mock_data ? "bg-amber-500/15 text-amber-300 border border-amber-500/30" : "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"}`}>
                  {health.is_mock_data ? `Mock Dataset (${health.n_creators} creators, ${health.n_posts} posts)` : `Real Dataset (${health.n_creators} creators)`}
                </span>
                <span className={`px-2.5 py-1 rounded-full font-medium ${health.llm.configured ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30" : "bg-slate-800 text-slate-300 border border-slate-700"}`}>
                  LLM: {health.llm.configured ? `Live (${health.llm.model})` : "Rule Fallback (set LLM_API_KEY in .env)"}
                </span>
              </>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button onClick={handleParseBrief} className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 flex items-center gap-1.5 transition">
              <Sparkles className="w-3.5 h-3.5 text-emerald-400" /> Parse Brief
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-end">
          <div className="lg:col-span-8">
            <label className="block text-xs font-medium text-slate-400 mb-1">Campaign Brief (Plain Language)</label>
            <textarea
              value={briefText}
              onChange={(e) => setBriefText(e.target.value)}
              rows={2}
              className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
            />
          </div>
          <div className="lg:col-span-2">
            <label className="block text-xs font-medium text-slate-400 mb-1">Budget (₹)</label>
            <input
              type="number"
              min={20000}
              step={50000}
              value={budget}
              onChange={(e) => setBudget(Number(e.target.value))}
              className="w-full rounded-lg bg-slate-950 border border-slate-800 px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
            />
          </div>
          <div className="lg:col-span-2">
            <button
              onClick={() => handleGenerate()}
              disabled={loading}
              className="w-full rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-semibold py-2 px-4 text-sm transition"
            >
              {loading ? "Optimizing..." : "Generate Plan"}
            </button>
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" /> {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Control Rail */}
        <aside className="lg:col-span-3 space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <h2 className="text-sm font-semibold text-slate-200 flex items-center gap-2"><Cpu className="w-4 h-4 text-emerald-400" /> AI Agents</h2>
            {([
              ["use_trend", "Trend Scout (LightGBM+Ridge)"],
              ["use_intel", "Influencer Intel (CQR)"],
              ["use_audit", "Campaign Auditor (Noisy-OR)"],
              ["use_live_llm", "Live LLM Decisions"],
            ] as const).map(([key, label]) => (
              <label key={key} className="flex items-center justify-between text-xs text-slate-300 cursor-pointer">
                <span>{label}</span>
                <input
                  type="checkbox"
                  checked={toggles[key]}
                  onChange={(e) => setToggles({ ...toggles, [key]: e.target.checked })}
                  className="accent-emerald-500 w-4 h-4"
                />
              </label>
            ))}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <h2 className="text-sm font-semibold text-slate-200">Editable Hard Limits</h2>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <label className="text-slate-400">Min creators</label>
                <input type="number" min={1} max={20} value={limits.min_creators} onChange={(e) => setLimits({ ...limits, min_creators: Number(e.target.value) })} className="mt-1 w-full rounded bg-slate-950 border border-slate-800 px-2 py-1" />
              </div>
              <div>
                <label className="text-slate-400">Max 1M+</label>
                <input type="number" min={0} max={10} value={limits.max_mega} onChange={(e) => setLimits({ ...limits, max_mega: Number(e.target.value) })} className="mt-1 w-full rounded bg-slate-950 border border-slate-800 px-2 py-1" />
              </div>
              <div>
                <label className="text-slate-400">Max posts</label>
                <input type="number" min={1} max={5} value={limits.max_posts} onChange={(e) => setLimits({ ...limits, max_posts: Number(e.target.value) })} className="mt-1 w-full rounded bg-slate-950 border border-slate-800 px-2 py-1" />
              </div>
              <div>
                <label className="text-slate-400">Max share</label>
                <input type="number" min={0.1} max={1} step={0.05} value={limits.max_share} onChange={(e) => setLimits({ ...limits, max_share: Number(e.target.value) })} className="mt-1 w-full rounded bg-slate-950 border border-slate-800 px-2 py-1" />
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-rose-500/30 bg-rose-950/20 p-4 space-y-3">
            <h2 className="text-sm font-semibold text-rose-200 flex items-center gap-2"><Zap className="w-4 h-4 text-rose-400" /> Break It Live</h2>
            <p className="text-xs text-slate-400">Plant a fault in a chosen creator to watch the Auditor react and the MILP plan adapt.</p>
            <input
              type="text"
              placeholder="Creator ID (e.g. c003)"
              value={faultCid}
              onChange={(e) => setFaultCid(e.target.value)}
              className="w-full rounded bg-slate-950 border border-slate-800 px-2.5 py-1.5 text-xs"
            />
            <select value={faultType} onChange={(e) => setFaultType(e.target.value)} className="w-full rounded bg-slate-950 border border-slate-800 px-2.5 py-1.5 text-xs">
              <option value="spike">5x Result Spike (14d)</option>
              <option value="gap">1/3 History Deleted (Gap)</option>
              <option value="replacement">Last 5 Captions Replaced</option>
            </select>
            <button onClick={handleStressTest} disabled={loading || !faultCid} className="w-full rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-white font-medium py-1.5 text-xs transition">
              Plant Fault &amp; Re-plan
            </button>
            {stressDiff && (
              <div className="text-xs bg-slate-950/80 rounded p-2 space-y-1 border border-slate-800">
                <div className="font-medium text-rose-300">Plan Diff:</div>
                {stressDiff.map((c) => (
                  <div key={c.creator_id} className="text-slate-300">
                    {c.creator_id}: {c.before_posts} → {c.after_posts} posts
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>

        {/* Main Workspace */}
        <section className="lg:col-span-9 space-y-6">
          {!plan ? (
            <div className="rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-12 text-center text-slate-400 text-sm">
              Click <span className="text-emerald-400 font-medium">Generate Plan</span> to run the 4-agent MILP optimizer.
            </div>
          ) : (
            <>
              {/* KPI Strip */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">Total Spend</div>
                  <div className="text-2xl font-bold text-white mt-1">₹{plan.spent.toLocaleString("en-IN")}</div>
                  <div className="text-xs text-slate-400 mt-0.5">₹{plan.remaining.toLocaleString("en-IN")} remaining</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">Creators Backed</div>
                  <div className="text-2xl font-bold text-white mt-1">{plan.creators.length}</div>
                  <div className="text-xs text-slate-400 mt-0.5">{plan.creators.reduce((s, c) => s + c.posts, 0)} total posts</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">Expected Range (80%)</div>
                  <div className="text-xl font-bold text-emerald-400 mt-1">{plan.total.low.toLocaleString()} – {plan.total.high.toLocaleString()}</div>
                  <div className="text-xs text-slate-400 mt-0.5">Mid {plan.total.mid.toLocaleString()}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="text-xs text-slate-400">Speed &amp; LLM Cost</div>
                  <div className="text-xl font-bold text-white mt-1">{(plan.runtime_seconds ?? 0).toFixed(2)}s</div>
                  <div className="text-xs text-slate-400 mt-0.5">
                    {String(llmTel?.mode || "rule_fallback")} (${Number(llmTel?.cost_usd || 0).toFixed(4)})
                  </div>
                </div>
              </div>

              {/* Spending Plan Table */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
                <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-white">Recommended Spending Plan</h2>
                  <span className="text-xs text-slate-400">as of {plan.as_of}</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-950/60 text-slate-400">
                      <tr>
                        <th className="px-4 py-2.5">Creator</th>
                        <th className="px-4 py-2.5">Followers</th>
                        <th className="px-4 py-2.5">Posts</th>
                        <th className="px-4 py-2.5">Cost (₹)</th>
                        <th className="px-4 py-2.5">80% Range / Post</th>
                        <th className="px-4 py-2.5">28d Publish Chance</th>
                        <th className="px-4 py-2.5">Audit Risk</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/80">
                      {plan.creators.map((c) => (
                        <tr key={c.creator_id} className="hover:bg-slate-800/40">
                          <td className="px-4 py-2.5 font-mono font-semibold text-emerald-300">{c.creator_id}</td>
                          <td className="px-4 py-2.5 text-slate-300">{c.followers.toLocaleString()}</td>
                          <td className="px-4 py-2.5 font-medium">{c.posts}</td>
                          <td className="px-4 py-2.5">₹{c.amount.toLocaleString("en-IN")}</td>
                          <td className="px-4 py-2.5 text-slate-300">{c.low.toLocaleString()} – {c.high.toLocaleString()}</td>
                          <td className="px-4 py-2.5">
                            <div className="flex gap-1">
                              {c.publish_chance.map((p, idx) => (
                                <span key={idx} className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-200">{Math.round(p * 100)}%</span>
                              ))}
                            </div>
                          </td>
                          <td className="px-4 py-2.5">
                            <span className={`px-2 py-0.5 rounded-full font-medium ${(c.audit_risk ?? 0) >= 0.4 ? "bg-amber-500/20 text-amber-300" : "bg-emerald-500/15 text-emerald-300"}`}>
                              {c.audit_risk !== null ? c.audit_risk.toFixed(2) : "off"}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Rejected & Disagreements */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2">
                  <h3 className="text-sm font-semibold text-slate-200">Strongest Rejected Candidates</h3>
                  <div className="space-y-2 text-xs">
                    {plan.rejected.map((r) => (
                      <div key={r.creator_id} className="rounded bg-slate-950/70 p-2.5 border border-slate-800/80">
                        <span className="font-mono font-semibold text-amber-300">{r.creator_id}</span> (₹{r.price_per_post.toLocaleString("en-IN")}/post): <span className="text-slate-300">{r.why}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2">
                  <h3 className="text-sm font-semibold text-slate-200 flex items-center gap-2"><ShieldAlert className="w-4 h-4 text-amber-400" /> Disagreements &amp; Risk Notes</h3>
                  <div className="space-y-2 text-xs">
                    {plan.disagreements.length === 0 ? (
                      <div className="text-slate-400">No agent disagreements triggered for these settings.</div>
                    ) : (
                      plan.disagreements.map((d, i) => (
                        <div key={i} className="rounded bg-slate-950/70 p-2.5 border border-slate-800/80">
                          <span className="font-mono font-semibold text-slate-100">{d.creators.join(", ")}</span>: {d.detail}. <em className="text-emerald-300">{d.settled}</em>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>

              {/* Sensitivity & Ledger Tabs */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
                <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 text-xs">
                  {([
                    ["flip", "Flip Points"],
                    ["change", "What Would Change It"],
                    ["ledger", "Disagreement Ledger"],
                    ["trends", "Trending Topics"],
                  ] as const).map(([t, label]) => (
                    <button key={t} onClick={() => setActiveTab(t)} className={`px-3 py-1.5 rounded-lg font-medium transition ${activeTab === t ? "bg-emerald-500 text-slate-950" : "bg-slate-800 text-slate-300 hover:bg-slate-700"}`}>
                      {label}
                    </button>
                  ))}
                </div>
                {activeTab === "flip" && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                    {plan.flip_points.map((f) => (
                      <div key={f.creator_id} className="rounded bg-slate-950/70 p-2.5 border border-slate-800 flex justify-between">
                        <span className="font-mono font-semibold text-slate-200">{f.creator_id} ({f.posts}p)</span>
                        <span className="text-slate-300">{f.note}</span>
                      </div>
                    ))}
                  </div>
                )}
                {activeTab === "change" && (
                  <div className="space-y-2 text-xs">
                    {plan.what_would_change_it.map((w, i) => (
                      <div key={i} className="rounded bg-slate-950/70 p-2.5 border border-slate-800 flex justify-between gap-4">
                        <span className="font-medium text-slate-200">{w.trigger}</span>
                        <span className="text-slate-400">{w.effect}</span>
                      </div>
                    ))}
                  </div>
                )}
                {activeTab === "ledger" && (
                  <div className="text-xs text-slate-300 bg-slate-950/70 p-3 rounded border border-slate-800 font-mono">
                    {JSON.stringify(ledger)}
                  </div>
                )}
                {activeTab === "trends" && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                    {trendTopics.slice(0, 12).map((t) => (
                      <div key={t.topic} className="rounded bg-slate-950/70 p-2.5 border border-slate-800">
                        <div className="font-semibold text-slate-200">#{t.rank} {t.topic}</div>
                        <div className="text-emerald-400">growth {t.growth}x ({t.past_posts} → {t.predicted_posts})</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Ask Copilot + Approve */}
              <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
                <form onSubmit={handleAsk} className="md:col-span-9 flex gap-2">
                  <div className="relative flex-1">
                    <MessageSquare className="w-4 h-4 text-slate-500 absolute left-3 top-2.5" />
                    <input
                      type="text"
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      placeholder="Ask: 'Why not c033?' or 'Cut budget to 600000'"
                      className="w-full rounded-lg bg-slate-900 border border-slate-800 pl-9 pr-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                  <button type="submit" className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-sm font-medium">Ask</button>
                </form>

                <div className="md:col-span-3 flex justify-end">
                  {plan.approved ? (
                    <div className="flex items-center gap-2 text-emerald-400 font-semibold text-sm">
                      <CheckCircle2 className="w-5 h-5" /> Plan Approved
                    </div>
                  ) : (
                    <button onClick={handleApprove} className="w-full rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold py-2 px-4 text-sm transition">
                      Approve Plan
                    </button>
                  )}
                </div>
              </div>

              {askReply && (
                <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-3 text-sm text-emerald-100 flex items-center justify-between gap-4">
                  <span>{askReply.answer}</span>
                  {askReply.suggested_budget && (
                    <button onClick={() => { setBudget(askReply.suggested_budget!); handleGenerate(askReply.suggested_budget); }} className="shrink-0 px-3 py-1 rounded bg-emerald-500 text-slate-950 text-xs font-semibold">
                      Apply ₹{askReply.suggested_budget.toLocaleString("en-IN")}
                    </button>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
