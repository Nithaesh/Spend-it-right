"use client";

import React, { useState } from "react";
import { MessageSquare, Send, Sparkles, X } from "lucide-react";
import { askCopilot } from "@/lib/api";
import { formatINR } from "@/lib/format";
import type { Limits, PlanResponse, Toggles } from "@/types/campaign";

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  mode?: string;
  suggestedBudget?: number;
}

const SUGGESTED_QUESTIONS = [
  "Why is this budget allocation optimal?",
  "What happens if we cut the budget to 600000?",
  "Which creator has the highest risk?",
  "How reliable are these predictions?",
];

export function AskCopilotDrawer({
  plan,
  toggles,
  limits,
  onApplyBudget,
}: {
  plan: PlanResponse | null;
  toggles: Toggles;
  limits: Limits;
  onApplyBudget: (budget: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  async function sendQuestion(q: string) {
    if (!plan || !q.trim()) return;
    setError(null);
    setMessages((prev) => [...prev, { role: "user", text: q }]);
    setInput("");
    setLoading(true);
    try {
      const res = await askCopilot({ question: q, plan, toggles, limits });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.answer,
          mode: String(res.telemetry?.mode || "deterministic"),
          suggestedBudget: res.suggested_budget,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach Ask Copilot.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      {/* Floating trigger */}
      <button
        type="button"
        onClick={() => setOpen(true)}
        disabled={!plan}
        title={plan ? "Ask about this plan" : "Generate a plan first"}
        className="fixed bottom-6 right-6 z-40 inline-flex items-center gap-2 px-4 py-3 rounded-full bg-ink text-paper font-medium text-xs shadow-[0_10px_30px_rgba(0,0,0,0.5)] hover:bg-accent hover:text-white disabled:opacity-40 transition-colors"
      >
        <MessageSquare className="w-4 h-4" />
        Ask about this plan
      </button>

      {/* Slide-over drawer */}
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <aside
            aria-label="Ask about this plan"
            className="relative z-10 w-full max-w-md bg-surface border-l border-line flex flex-col h-full shadow-[-24px_0_60px_rgba(0,0,0,0.5)]"
          >
            <div className="px-5 py-4 border-b border-line flex items-start justify-between gap-3">
              <div>
                <h2 className="text-[16px] font-semibold leading-none tracking-[-0.01em] text-ink flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-accent" /> Ask about this plan
                </h2>
                <p className="text-[11px] text-ink-3 mt-1.5 leading-relaxed">
                  Ask about creators, risk, or what a different budget would do.
                </p>
              </div>
              <button
                onClick={() => setOpen(false)}
                className="p-1 text-ink-3 hover:text-ink"
                aria-label="Close panel"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {messages.length === 0 && (
                <div className="space-y-2">
                  <div className="text-xs text-ink-3">Suggested questions</div>
                  <div className="flex flex-col gap-1.5">
                    {SUGGESTED_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        onClick={() => sendQuestion(q)}
                        className="text-left text-xs px-3.5 py-2.5 rounded-xl bg-paper hover:bg-surface-2 text-ink-2 hover:text-ink border border-line transition-colors"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((m, idx) => (
                <div
                  key={idx}
                  className={`rounded-2xl p-3.5 text-xs leading-relaxed ${
                    m.role === "user"
                      ? "bg-ink text-paper ml-8 rounded-br-md"
                      : "bg-paper border border-line text-ink-2 mr-4 rounded-bl-md space-y-2"
                  }`}
                >
                  <div>{m.text}</div>
                  {m.mode && (
                    <div className="text-[10px] font-mono text-ink-3">source: {m.mode}</div>
                  )}
                  {m.suggestedBudget && (
                    <button
                      onClick={() => {
                        onApplyBudget(m.suggestedBudget!);
                        setOpen(false);
                      }}
                      className="px-2.5 py-1 rounded-full bg-ink text-paper hover:bg-accent font-medium text-[11px] transition-colors"
                    >
                      Apply {formatINR(m.suggestedBudget)}
                    </button>
                  )}
                </div>
              ))}
              {loading && <div className="text-xs text-ink-3">Querying optimizer…</div>}
              {error && <div className="text-xs text-bad">{error}</div>}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendQuestion(input);
              }}
              className="p-4 border-t border-line flex gap-2"
            >
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about a creator or a budget…"
                aria-label="Your question"
                className="flex-1 rounded-full bg-paper border border-line px-4 py-2.5 text-xs text-ink placeholder:text-ink-3 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
              />
              <button
                type="submit"
                disabled={loading || !input.trim()}
                className="px-3.5 py-2.5 rounded-full bg-ink text-paper hover:bg-accent disabled:opacity-40 transition-colors"
                aria-label="Send question"
              >
                <Send className="w-3.5 h-3.5" />
              </button>
            </form>
          </aside>
        </div>
      )}
    </>
  );
}
