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
      {/* Floating Trigger */}
      <button
        type="button"
        onClick={() => setOpen(true)}
        disabled={!plan}
        title={plan ? "Ask Spend It Right about this plan" : "Generate a plan first"}
        className="fixed bottom-6 right-6 z-40 inline-flex items-center gap-2 px-4 py-3 rounded-full bg-gradient-to-r from-[#9885FF] to-[#829EFF] text-[#090A0E] font-semibold text-xs shadow-[0_8px_30px_rgba(152,133,255,0.35)] hover:opacity-95 disabled:opacity-40 transition"
      >
        <MessageSquare className="w-4 h-4" />
        Ask Spend It Right
      </button>

      {/* Slide-over Drawer */}
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div className="fixed inset-0 bg-black/65 backdrop-blur-xs" onClick={() => setOpen(false)} />
          <aside className="relative z-10 w-full max-w-md bg-[#191A22] border-l border-white/[0.10] flex flex-col h-full shadow-2xl">
            <div className="px-5 py-4 border-b border-white/[0.08] flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-[#F3F3F7] flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-[#9885FF]" /> Ask Spend It Right
                </h2>
                <p className="text-[11px] text-[#A1A2B0]">
                  Ask about creators, risks, or counterfactual budgets.
                </p>
              </div>
              <button onClick={() => setOpen(false)} className="p-1 text-[#737585] hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {messages.length === 0 && (
                <div className="space-y-2">
                  <div className="text-xs text-[#737585]">Suggested questions:</div>
                  <div className="flex flex-col gap-1.5">
                    {SUGGESTED_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        onClick={() => sendQuestion(q)}
                        className="text-left text-xs px-3 py-2 rounded-lg bg-[#20212B] hover:bg-[#252631] text-[#A1A2B0] hover:text-[#F3F3F7] border border-white/[0.06] transition"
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
                  className={`rounded-xl p-3 text-xs leading-relaxed ${
                    m.role === "user"
                      ? "bg-[#9885FF]/15 border border-[#9885FF]/30 text-[#F3F3F7] ml-8"
                      : "bg-[#20212B] border border-white/[0.08] text-[#A1A2B0] mr-4 space-y-2"
                  }`}
                >
                  <div>{m.text}</div>
                  {m.mode && (
                    <div className="text-[10px] font-mono text-[#737585]">source: {m.mode}</div>
                  )}
                  {m.suggestedBudget && (
                    <button
                      onClick={() => {
                        onApplyBudget(m.suggestedBudget!);
                        setOpen(false);
                      }}
                      className="px-2.5 py-1 rounded bg-[#9885FF] text-[#090A0E] font-semibold text-[11px]"
                    >
                      Apply {formatINR(m.suggestedBudget)}
                    </button>
                  )}
                </div>
              ))}
              {loading && <div className="text-xs text-[#737585]">Querying optimizer…</div>}
              {error && <div className="text-xs text-[#F16F7E]">{error}</div>}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendQuestion(input);
              }}
              className="p-4 border-t border-white/[0.08] flex gap-2"
            >
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about a creator ID or budget…"
                className="flex-1 rounded-lg bg-[#101116] border border-white/[0.08] px-3 py-2 text-xs text-[#F3F3F7] placeholder:text-[#737585] focus:outline-none focus:border-[#9885FF]"
              />
              <button
                type="submit"
                disabled={loading || !input.trim()}
                className="px-3 py-2 rounded-lg bg-[#9885FF] text-[#090A0E] disabled:opacity-40 transition"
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
