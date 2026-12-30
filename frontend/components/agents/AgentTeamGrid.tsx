"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp, Cpu, Scale, ShieldCheck, TrendingUp } from "lucide-react";
import type { Toggles } from "@/types/campaign";

interface AgentSpec {
  id: string;
  code: string;
  name: string;
  toggleKey: keyof Toggles;
  purpose: string;
  model: string;
  evaluation: string;
  icon: React.ComponentType<{ className?: string }>;
  accent: string;
}

const AGENTS: AgentSpec[] = [
  {
    id: "trend",
    code: "AGENT 01",
    name: "Trend Scout",
    toggleKey: "use_trend",
    purpose: "Identifies emerging topics and 4-week niche momentum.",
    model: "Walk-forward LightGBM (L1) + Ridge ensemble on 8 weekly topic counts.",
    evaluation: "4.60 / 10 avg hits across five plan dates (vs 1.00 baseline).",
    icon: TrendingUp,
    accent: "text-[#829EFF] bg-[#829EFF]/10 border-[#829EFF]/25",
  },
  {
    id: "intel",
    code: "AGENT 02",
    name: "Influencer Intel",
    toggleKey: "use_intel",
    purpose: "Predicts creator post performance and calibrated 80% uncertainty.",
    model: "LightGBM L1 + Quantile (0.10/0.90) + CQR + Duan smearing (no follower features).",
    evaluation: "Main MAE 0.8820, Planning MAE 0.8884, 77.9%–82.6% coverage.",
    icon: Cpu,
    accent: "text-[#B99AFB] bg-[#B99AFB]/10 border-[#B99AFB]/25",
  },
  {
    id: "audit",
    code: "AGENT 03",
    name: "Campaign Auditor",
    toggleKey: "use_audit",
    purpose: "Detects engagement spikes, posting gaps, and topic replacements.",
    model: "55-feature calibrated blend (LogReg + HistGB + RandomForest) Noisy-OR.",
    evaluation: "7.95–8.10 / 10 fault detection across held-out evaluation draws.",
    icon: ShieldCheck,
    accent: "text-[#F1B866] bg-[#F1B866]/10 border-[#F1B866]/25",
  },
  {
    id: "planner",
    code: "AGENT 04",
    name: "Budget Planner",
    toggleKey: "use_live_llm",
    purpose: "Optimizes creator mix, post counts, and budget under hard constraints.",
    model: "PuLP MILP weighted by 28-day publish probability + LLM conflict resolution.",
    evaluation: "+17.9% vs most-followed baseline across 5-date backtest.",
    icon: Scale,
    accent: "text-[#4BCBA5] bg-[#4BCBA5]/10 border-[#4BCBA5]/25",
  },
];

export function AgentTeamGrid({
  toggles,
  onToggle,
  running,
  hasPlan,
}: {
  toggles: Toggles;
  onToggle: (key: keyof Toggles) => void;
  running: boolean;
  hasPlan: boolean;
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  return (
    <section id="agents" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-[#F3F3F7]">Your Campaign Intelligence Team</h2>
          <p className="text-xs text-[#A1A2B0]">
            Four specialized agents independently analyze your campaign before recommendations are finalized.
          </p>
        </div>
        <div className="text-[11px] text-[#737585] font-mono">
          {running ? "Executing optimization pipeline…" : hasPlan ? "Pipeline synced with latest plan" : "Ready"}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {AGENTS.map((agent) => {
          const Icon = agent.icon;
          const active = toggles[agent.toggleKey];
          const isOpen = !!expanded[agent.id];
          const toggleLabel = agent.id === "planner" ? "Live LLM" : active ? "Enabled" : "Bypassed";

          return (
            <div
              key={agent.id}
              className="rounded-2xl bg-[#191A22] border border-white/[0.08] p-4 flex flex-col justify-between hover:border-white/[0.15] transition"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className={`w-9 h-9 rounded-xl border flex items-center justify-center ${agent.accent}`}>
                    <Icon className="w-4 h-4" />
                  </div>
                  <button
                    type="button"
                    onClick={() => onToggle(agent.toggleKey)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition ${
                      active
                        ? "bg-[#4BCBA5]/10 text-[#4BCBA5] border-[#4BCBA5]/30"
                        : "bg-[#252631] text-[#737585] border-white/[0.08]"
                    }`}
                  >
                    {toggleLabel}
                  </button>
                </div>

                <div>
                  <div className="text-[10px] font-mono tracking-[0.1em] text-[#737585]">{agent.code}</div>
                  <h3 className="text-sm font-semibold text-[#F3F3F7] mt-0.5">{agent.name}</h3>
                  <p className="text-xs text-[#A1A2B0] mt-1 leading-relaxed">{agent.purpose}</p>
                </div>
              </div>

              <div className="mt-4 pt-3 border-t border-white/[0.06] space-y-2">
                <div className="text-[11px] text-[#A1A2B0] font-mono leading-snug">{agent.evaluation}</div>
                <button
                  type="button"
                  onClick={() => setExpanded((prev) => ({ ...prev, [agent.id]: !prev[agent.id] }))}
                  className="flex items-center gap-1 text-[11px] text-[#9885FF] hover:text-[#B99AFB] transition"
                >
                  {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                  {isOpen ? "Hide model details" : "Model details"}
                </button>
                {isOpen && (
                  <div className="rounded-lg bg-[#20212B] p-2.5 text-[11px] text-[#A1A2B0] leading-relaxed">
                    {agent.model}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
