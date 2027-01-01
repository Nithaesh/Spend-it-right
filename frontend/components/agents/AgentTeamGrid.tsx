"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp, Cpu, Scale, ShieldCheck, TrendingUp } from "lucide-react";
import type { Toggles } from "@/types/campaign";

interface AgentSpec {
  id: string;
  index: string;
  name: string;
  toggleKey: keyof Toggles;
  purpose: string;
  model: string;
  evaluation: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
}

const AGENTS: AgentSpec[] = [
  {
    id: "trend",
    index: "01",
    name: "Trend Scout",
    toggleKey: "use_trend",
    purpose: "Finds emerging topics and 4-week niche momentum.",
    model: "Walk-forward LightGBM (L1) + Ridge ensemble on 8 weekly topic counts.",
    evaluation: "4.60 / 10 average hits across five plan dates (vs 1.00 baseline).",
    icon: TrendingUp,
  },
  {
    id: "intel",
    index: "02",
    name: "Influencer Intel",
    toggleKey: "use_intel",
    purpose: "Predicts creator post performance and a calibrated 80% range.",
    model: "LightGBM L1 + Quantile (0.10/0.90) + CQR + Duan smearing (no follower features).",
    evaluation: "Main MAE 0.8820, planning MAE 0.8884, 77.9%–82.6% coverage.",
    icon: Cpu,
  },
  {
    id: "audit",
    index: "03",
    name: "Campaign Auditor",
    toggleKey: "use_audit",
    purpose: "Detects engagement spikes, posting gaps, and topic swaps.",
    model: "55-feature calibrated blend (LogReg + HistGB + RandomForest) Noisy-OR.",
    evaluation: "7.95–8.10 / 10 fault detection across held-out evaluation draws.",
    icon: ShieldCheck,
  },
  {
    id: "planner",
    index: "04",
    name: "Budget Planner",
    toggleKey: "use_live_llm",
    purpose: "Picks the creator mix, post counts, and spend under hard limits.",
    model: "PuLP MILP weighted by 28-day publish chance + LLM conflict resolution.",
    evaluation: "+51.7% vs most-followed over five walk-forward dates; about equal to the same planner with all agents off.",
    icon: Scale,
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
    <section id="agents" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-semibold leading-none tracking-[-0.01em] text-ink">
            Your campaign intelligence team
          </h2>
          <p className="text-xs text-ink-3 mt-1.5 max-w-xl leading-relaxed">
            Four agents check your campaign on their own before the final plan is set.
          </p>
        </div>
        <div className="text-[11px] text-ink-3 font-mono">
          {running ? "Running optimization pipeline…" : hasPlan ? "Synced with latest plan" : "Ready"}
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
              className="rounded-[18px] bg-surface border border-line p-5 flex flex-col justify-between gap-4 transition-colors hover:border-line-strong"
            >
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="w-9 h-9 rounded-xl bg-paper border border-line flex items-center justify-center text-ink-2">
                    <Icon className="w-4 h-4" strokeWidth={1.75} />
                  </div>
                  <button
                    type="button"
                    onClick={() => onToggle(agent.toggleKey)}
                    aria-pressed={active}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium border transition-colors ${
                      active
                        ? "bg-ok/10 text-ok border-ok/25"
                        : "bg-paper text-ink-3 border-line"
                    }`}
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${active ? "bg-ok" : "bg-ink-3"}`}
                      aria-hidden="true"
                    />
                    {toggleLabel}
                  </button>
                </div>

                <div>
                  <div className="text-[11px] font-mono text-ink-3">{agent.index}</div>
                  <h3 className="text-[15px] font-semibold text-ink mt-1">{agent.name}</h3>
                  <p className="text-xs text-ink-2 mt-1.5 leading-relaxed">{agent.purpose}</p>
                </div>
              </div>

              <div className="pt-4 border-t border-line space-y-2">
                <div className="text-[11px] text-ink-2 font-mono leading-relaxed">{agent.evaluation}</div>
                <button
                  type="button"
                  onClick={() => setExpanded((prev) => ({ ...prev, [agent.id]: !prev[agent.id] }))}
                  aria-expanded={isOpen}
                  className="flex items-center gap-1 text-[11px] font-medium text-accent hover:underline"
                >
                  {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                  {isOpen ? "Hide model details" : "Model details"}
                </button>
                {isOpen && (
                  <div className="rounded-lg bg-paper border border-line p-3 text-[11px] text-ink-2 leading-relaxed">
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
