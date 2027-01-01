"use client";

import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { MessageCircle, Send, X } from "lucide-react";
import { ApiError, RequestCancelledError, askCopilot } from "@/lib/api";
import { formatINR, formatNumber } from "@/lib/format";
import { DUR, EASE, SPRING, springOrNone } from "@/lib/motion";
import type { BriefData, Limits, PlanResponse, Toggles } from "@/types/campaign";

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  mode?: string;
  suggestedBudget?: number;
  previewSummary?: string;
}

const SUGGESTED = [
  "What happens if we cut the budget to 600000?",
  "Which creator has the highest risk?",
  "Exclude the topic skincare",
  "Set risk tolerance to low",
];

export function AskDrawer({
  plan,
  toggles,
  limits,
  brief,
  onApplyBudget,
  openSignal = 0,
}: {
  plan: PlanResponse | null;
  toggles: Toggles;
  limits: Limits;
  brief?: BriefData;
  onApplyBudget: (budget: number) => void;
  /** Change this number to open the drawer from outside (for example, the command palette). */
  openSignal?: number;
}) {
  const reduce = useReducedMotion();
  const [open, setOpen] = useState(false);
  const [seenSignal, setSeenSignal] = useState(openSignal);
  // Open from outside (command palette): adjust state during render, not in an effect.
  if (openSignal !== seenSignal) {
    setSeenSignal(openSignal);
    if (openSignal > 0) setOpen(true);
  }
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open) {
      const t = window.setTimeout(() => inputRef.current?.focus(), 260);
      return () => window.clearTimeout(t);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    if (open) listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading, open]);

  useEffect(() => () => abortRef.current?.abort(), []);

  async function send(question: string) {
    const q = question.trim();
    if (!plan || !q || loading) return;
    setError(null);
    setMessages((prev) => [...prev, { role: "user", text: q }]);
    setInput("");
    setLoading(true);
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const res = await askCopilot({ question: q, plan, toggles, limits, brief }, ctrl.signal);
      const preview = res.preview_plan;
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.answer,
          mode: String(res.telemetry?.mode || "deterministic"),
          suggestedBudget: res.suggested_budget,
          previewSummary: preview
            ? `${preview.creators.length} creators · ${formatINR(preview.spent)} placed · likely ${formatNumber(
                preview.total.low
              )}–${formatNumber(preview.total.high)} views`
            : undefined,
        },
      ]);
    } catch (err) {
      if (err instanceof RequestCancelledError) return;
      setError(
        err instanceof ApiError
          ? err.message
          : "The answer did not come back. Check the backend and try again."
      );
    } finally {
      if (abortRef.current === ctrl) setLoading(false);
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        disabled={!plan}
        className="press fixed right-4 bottom-4 z-30 inline-flex min-h-[48px] items-center gap-2 rounded-full bg-ink px-5 text-[14px] font-medium text-bg shadow-[0_12px_32px_rgba(0,0,0,0.5)] hover:opacity-90 disabled:opacity-40 sm:right-6 sm:bottom-6"
      >
        <MessageCircle className="h-4 w-4" aria-hidden="true" />
        Ask about this plan
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            key="ask"
            className="fixed inset-0 z-50 flex justify-end"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: DUR.micro, ease: EASE }}
          >
            <div
              className="absolute inset-0 bg-black/65"
              onClick={() => setOpen(false)}
              aria-hidden="true"
            />
            <motion.aside
              role="dialog"
              aria-modal="true"
              aria-label="Ask about this plan"
              initial={reduce ? false : { x: "100%" }}
              animate={{ x: 0 }}
              exit={reduce ? { opacity: 0 } : { x: "100%" }}
              transition={springOrNone(reduce, SPRING.drawer)}
              className="relative z-10 flex h-full w-full max-w-[460px] flex-col border-l border-line-strong bg-panel"
            >
              <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
                <div>
                  <h2 className="font-display text-[18px] leading-none font-semibold tracking-[-0.01em] text-ink">
                    Ask about this plan
                  </h2>
                  <p className="mt-2 text-[13px] leading-relaxed text-muted">
                    Ask about a creator, the risk, or what a different budget would do. Answers
                    use the numbers in your plan.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label="Close ask panel"
                  className="press flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-line text-muted hover:text-ink"
                >
                  <X className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>

              <div ref={listRef} className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
                {messages.length === 0 && (
                  <div>
                    <div className="text-[13px] text-muted-2">Try one of these</div>
                    <div className="mt-2 flex flex-col gap-1.5">
                      {SUGGESTED.map((q) => (
                        <button
                          key={q}
                          type="button"
                          onClick={() => send(q)}
                          className="press min-h-[44px] rounded-[10px] border border-line bg-bg px-3.5 py-2.5 text-left text-[14px] leading-snug text-ink/90 hover:border-line-strong hover:text-ink"
                        >
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {messages.map((m, i) => (
                  <div
                    key={i}
                    className={
                      m.role === "user"
                        ? "ml-10 rounded-[14px] rounded-br-[4px] bg-ink px-4 py-3 text-[14px] leading-relaxed text-bg"
                        : "mr-4 space-y-2 rounded-[14px] rounded-bl-[4px] border border-line bg-bg px-4 py-3 text-[14px] leading-relaxed text-ink/90"
                    }
                  >
                    <p>{m.text}</p>
                    {m.role === "assistant" && m.previewSummary && (
                      <p className="num text-[13px] text-muted">{m.previewSummary}</p>
                    )}
                    {m.role === "assistant" && m.suggestedBudget && (
                      <button
                        type="button"
                        onClick={() => {
                          onApplyBudget(m.suggestedBudget as number);
                          setOpen(false);
                        }}
                        className="press inline-flex min-h-[40px] items-center rounded-full bg-ink px-4 text-[13px] font-medium text-bg hover:opacity-90"
                      >
                        Set the budget to {formatINR(m.suggestedBudget)}
                      </button>
                    )}
                    {m.role === "assistant" && m.suggestedBudget && (
                      <p className="text-[12px] text-muted-2">
                        This fills the budget box. Press Plan campaign to run it.
                      </p>
                    )}
                    {m.role === "assistant" && m.mode && (
                      <p className="text-[12px] text-muted-2">Answered by: {m.mode}</p>
                    )}
                  </div>
                ))}

                {loading && (
                  <div className="mr-4 flex items-center gap-2 rounded-[14px] border border-line bg-bg px-4 py-3 text-[14px] text-muted">
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" aria-hidden="true" />
                    Checking your plan…
                  </div>
                )}
                {error && (
                  <div role="alert" className="rounded-[10px] border border-excluded/30 bg-excluded-soft px-4 py-3 text-[14px] text-ink">
                    {error}
                  </div>
                )}
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  send(input);
                }}
                className="flex items-center gap-2 border-t border-line px-5 py-4"
              >
                <input
                  ref={inputRef}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask about a creator, a topic, risk or a budget…"
                  aria-label="Your question"
                  className="min-h-[48px] flex-1 rounded-full border border-line bg-bg px-4 text-[14px] text-ink placeholder:text-muted-2 focus:border-accent focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={loading || !input.trim()}
                  aria-label="Send question"
                  className="press flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-ink text-bg hover:opacity-90 disabled:opacity-40"
                >
                  <Send className="h-4 w-4" aria-hidden="true" />
                </button>
              </form>
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
