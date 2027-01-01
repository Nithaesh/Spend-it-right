"use client";

import React, { useMemo } from "react";
import Link from "next/link";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Check, ShieldAlert } from "lucide-react";
import { MoneyBar } from "@/components/money/MoneyBar";
import { CountUp } from "@/components/money/CountUp";
import { CreatorRows } from "@/components/plan/CreatorRows";
import { AskDrawer } from "@/components/plan/AskDrawer";
import { formatINR, formatNumber, formatSigned, shortCreatorId } from "@/lib/format";
import { SPRING, revealChild, revealParent, springOrNone } from "@/lib/motion";
import {
  disagreementAgents,
  disagreementTitle,
  rejectedWhy,
  sentenceCase,
} from "@/lib/planText";
import type { BriefData, LedgerSummary, Limits, LlmTelemetry, PlanResponse, Toggles } from "@/types/campaign";

function SectionTick() {
  return <span className="h-5 w-[3px] shrink-0 self-center rounded-full bg-accent" aria-hidden="true" />;
}

/** Honest note about whether the live LLM ran for this plan. */
function LlmNote({
  telemetry,
  decisionsCount,
  liveOn,
}: {
  telemetry: LlmTelemetry | null;
  decisionsCount: number;
  liveOn: boolean;
}) {
  if (!telemetry) return null;
  const live = telemetry.mode === "live_llm";
  const tokens = (telemetry.tokens_in ?? 0) + (telemetry.tokens_out ?? 0);
  const cached = (telemetry.latency_ms ?? 0) === 0;
  return (
    <div className="mt-5 rounded-[10px] border border-line bg-panel px-3.5 py-2.5 text-[13px] leading-relaxed text-muted">
      <span
        className={`inline-flex items-center gap-1.5 font-medium ${live ? "text-ok" : "text-risk"}`}
      >
        <span className="dot-live h-1.5 w-1.5 rounded-full bg-current text-current" aria-hidden="true" />
        {live ? "LLM review ran" : "Rule fallback"}
      </span>{" "}
      {live ? (
        <span className="num">
          <span aria-hidden="true">·</span> {telemetry.model || "the live model"} re-checked{" "}
          {decisionsCount} flagged audit decision{decisionsCount === 1 ? "" : "s"}{" "}
          <span aria-hidden="true">·</span> {formatNumber(tokens)} tokens ({formatNumber(telemetry.tokens_in ?? 0)}{" "}
          in, {formatNumber(telemetry.tokens_out ?? 0)} out){" "}
          {cached ? (
            <>
              <span aria-hidden="true">·</span> answered from the local cache
            </>
          ) : (
            <>
              <span aria-hidden="true">·</span> {((telemetry.latency_ms ?? 0) / 1000).toFixed(1)}s of API time
            </>
          )}
          {(telemetry.guardrail_rejections ?? 0) > 0 && (
            <>
              {" "}
              <span aria-hidden="true">·</span> {telemetry.guardrail_rejections} answer(s) rejected by the
              number check
            </>
          )}
        </span>
      ) : (
        <span>
          <span aria-hidden="true">·</span>{" "}
          {!liveOn
            ? "the Live LLM review switch is off for this plan, so rules settled the conflicts."
            : telemetry.error
              ? `the LLM call failed (${String(telemetry.error).slice(0, 90)}), so rules settled the conflicts.`
              : "no LLM key is set on the backend, so rules settled the conflicts."}
        </span>
      )}
    </div>
  );
}

function Head({
  id,
  title,
  count,
  children,
}: {
  id?: string;
  title: string;
  count?: number;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-4 border-b border-line pb-4">
      <div className="flex items-center gap-2.5">
        <SectionTick />
        <h2
          id={id}
          className="font-display text-[clamp(1.45rem,2.2vw,2rem)] leading-tight font-semibold tracking-[-0.025em] text-ink"
        >
          {title}
          {count !== undefined && (
            <span className="num ml-2 align-middle text-[15px] font-medium text-accent">
              {count}
            </span>
          )}
        </h2>
      </div>
      {children && (
        <p className="mt-2 max-w-[56ch] text-[14px] leading-relaxed text-muted">{children}</p>
      )}
    </div>
  );
}

export function PlanResults({
  plan,
  ledger,
  telemetry,
  decisionsCount,
  approving,
  onOpenApprove,
  toggles,
  limits,
  brief,
  onApplyBudget,
  askSignal,
}: {
  plan: PlanResponse;
  ledger: LedgerSummary | null;
  telemetry: LlmTelemetry | null;
  decisionsCount: number;
  approving: boolean;
  onOpenApprove: () => void;
  toggles: Toggles;
  limits: Limits;
  brief?: BriefData;
  onApplyBudget: (budget: number) => void;
  askSignal: number;
}) {
  const reduce = useReducedMotion();

  const segments = useMemo(
    () =>
      plan.creators.map((c) => ({
        key: c.creator_id,
        label: c.creator_name || c.display_name || shortCreatorId(c.creator_id),
        amount: c.amount,
        posts: c.posts,
        // Per-post range times posts, so the bar matches the creator's total "Likely views".
        low: c.low * c.posts,
        high: c.high * c.posts,
        risk: c.audit_risk,
      })),
    [plan.creators]
  );

  const signature = useMemo(
    () =>
      `${plan.budget}|${plan.spent}|${plan.approved ? "a" : "d"}|${plan.creators
        .map((c) => `${c.creator_id}:${c.posts}`)
        .join(",")}`,
    [plan]
  );

  const totalPosts = useMemo(
    () => plan.creators.reduce((sum, c) => sum + c.posts, 0),
    [plan.creators]
  );

  const owned = ledger?.decisions_applied ?? 0;

  return (
    <motion.div variants={revealParent} initial="hidden" animate="show" className="space-y-14 pb-6">
      {/* 1. The money bar and the likely range */}
      <motion.section
        variants={revealChild}
        aria-label="Money bar and likely range"
        className="rounded-[16px] border border-line bg-panel p-5 sm:p-7"
      >
        <div className="grid grid-cols-1 gap-x-10 gap-y-7 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-8">
            <MoneyBar
              budget={plan.budget}
              segments={segments}
              spent={plan.spent}
              remaining={plan.remaining}
              size="lg"
              resetKey={signature}
              caption="Where the money goes"
              meta={`Budget ${formatINR(plan.budget)}`}
            />
          </div>

          <div className="lg:col-span-4 lg:border-l lg:border-line lg:pl-8">
            <div className="text-[13px] text-muted">Likely views</div>
            <div className="font-display num text-grad-accent mt-1 text-[clamp(2.2rem,3.6vw,3rem)] leading-none font-semibold tracking-[-0.03em]">
              <CountUp value={plan.total.mid} format={(v) => formatNumber(v)} />
            </div>
            <div className="num mt-2 text-[14px] text-muted">
              80% range {formatNumber(plan.total.low)}–{formatNumber(plan.total.high)}
            </div>
            <dl className="num mt-4 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line pt-4 text-[14px]">
              <div>
                <dt className="text-[13px] text-muted-2">Creators</dt>
                <dd className="mt-0.5 text-ink">
                  <CountUp value={plan.creators.length} format={(v) => String(Math.round(v))} />
                </dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-2">Posts</dt>
                <dd className="mt-0.5 text-ink">
                  <CountUp value={totalPosts} format={(v) => String(Math.round(v))} />
                </dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-2">Spent</dt>
                <dd className="mt-0.5 font-medium text-ok">
                  <CountUp value={plan.spent} format={(v) => formatINR(v)} />
                </dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-2">Unspent</dt>
                <dd className={`mt-0.5 font-medium ${plan.remaining > 0 ? "text-risk" : "text-ok"}`}>
                  <CountUp value={plan.remaining} format={(v) => formatINR(v)} />
                </dd>
              </div>
            </dl>
          </div>
        </div>
      </motion.section>

      {/* 2. Backed creators */}
      <motion.section variants={revealChild} id="backed" aria-labelledby="backed-title">
        <Head id="backed-title" title="Backed creators" count={plan.creators.length}>
          Every creator the plan pays. Open a row for the case for it, or sort to reorder the list.
        </Head>
        <CreatorRows key={signature} creators={plan.creators} />
      </motion.section>

      {/* 3. Left out */}
      <motion.section variants={revealChild} id="left-out" aria-labelledby="left-out-title">
        <Head id="left-out-title" title="Left out" count={plan.rejected.length}>
          Eligible creators the planner did not pay, and the reason.
        </Head>
        {plan.rejected.length === 0 ? (
          <p className="border-t border-line pt-4 text-[14px] text-muted">
            No eligible creator was left out at this budget.
          </p>
        ) : (
          <ul>
            {plan.rejected.map((r) => (
              <li
                key={r.creator_id}
                className="grid grid-cols-12 gap-x-4 gap-y-1 border-t border-line py-3.5"
              >
                <span className="font-display col-span-12 truncate text-[16px] font-semibold tracking-[-0.01em] text-excluded sm:col-span-4">
                  {r.creator_name || r.display_name || shortCreatorId(r.creator_id)}
                </span>
                <span className="col-span-12 text-[14px] leading-relaxed text-muted sm:col-span-6">
                  {rejectedWhy(r)}
                </span>
                <span className="num col-span-12 text-[14px] text-muted-2 sm:col-span-2 sm:text-right">
                  {formatINR(r.price_per_post)} per post
                </span>
              </li>
            ))}
          </ul>
        )}
      </motion.section>

      {/* 4. How the agents decided: two columns on thin rules, then flip points */}
      <motion.section
        variants={revealChild}
        aria-label="How the agents decided"
        className="grid grid-cols-1 gap-x-10 gap-y-10 lg:grid-cols-12"
      >
        <div id="disagreements" className="lg:col-span-7">
          <div className="flex items-center gap-2.5 border-b border-line pb-4">
            <SectionTick />
            <h2 className="font-display text-[clamp(1.4rem,2vw,1.8rem)] leading-tight font-semibold tracking-[-0.02em] text-ink">
              Where the agents disagreed
            </h2>
          </div>
          <LlmNote telemetry={telemetry} decisionsCount={decisionsCount} liveOn={toggles.use_live_llm} />
          {plan.disagreements.length === 0 ? (
            <p className="mt-4 text-[14px] leading-relaxed text-muted">
              The agents agreed on every pick for this plan.
            </p>
          ) : (
            <ul>
              {plan.disagreements.map((d, i) => (
                <li key={i} className="border-b border-line py-4">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                    <span className="font-display text-[16px] font-semibold tracking-[-0.01em] text-ink">
                      {disagreementTitle(d)}
                    </span>
                    <span className="text-[12px] text-muted-2">{disagreementAgents(d.type)}</span>
                  </div>
                  <p className="mt-1.5 text-[14px] leading-relaxed text-muted">{d.detail}</p>
                  <p className="mt-1.5 text-[14px] leading-relaxed text-ink/85">
                    {sentenceCase(d.settled)}
                  </p>
                </li>
              ))}
            </ul>
          )}
          {ledger && (
            <p className="num mt-4 text-[13px] leading-relaxed text-muted-2">
              Ledger check: on the 28-day test window, following the {owned} audit decision
              {owned === 1 ? "" : "s"} gave {formatSigned(ledger.net_gain)} actual views against
              ignoring them ({formatNumber(ledger.actual_with_decisions)} vs{" "}
              {formatNumber(ledger.actual_ignoring_decisions)}).
            </p>
          )}
        </div>

        <div id="changes" className="lg:col-span-5 lg:border-l lg:border-line lg:pl-8">
          <div className="flex items-center gap-2.5 border-b border-line pb-4">
            <SectionTick />
            <h2 className="font-display text-[clamp(1.4rem,2vw,1.8rem)] leading-tight font-semibold tracking-[-0.02em] text-ink">
              What would change this plan
            </h2>
          </div>
          {plan.what_would_change_it.length === 0 ? (
            <p className="mt-4 text-[14px] text-muted">
              Nothing tested changed this plan.
            </p>
          ) : (
            <ul>
              {plan.what_would_change_it.map((w, i) => (
                <li key={i} className="border-b border-line py-3.5">
                  <div className="text-[14px] text-ink">{sentenceCase(w.trigger)}</div>
                  <div className="mt-0.5 text-[14px] text-muted">Result: {w.effect}</div>
                </li>
              ))}
            </ul>
          )}
        </div>

      </motion.section>

      {/* 5. Flip points: compact grid across the page */}
      <motion.section variants={revealChild} id="flip" aria-labelledby="flip-title">
        <Head id="flip-title" title="Flip points" count={plan.flip_points.length}>
          How far a creator&apos;s likely views can fall before the planner drops or trims them.
        </Head>
        {plan.flip_points.length === 0 ? (
          <p className="border-t border-line pt-4 text-[14px] text-muted">No flip points at this budget.</p>
        ) : (
          <ul className="grid grid-cols-1 gap-x-8 sm:grid-cols-2 lg:grid-cols-3">
            {plan.flip_points.map((f) => (
              <li key={f.creator_id} className="border-t border-line py-3.5">
                <div className="truncate text-[14px] text-ink">
                  {f.creator_name || f.display_name || shortCreatorId(f.creator_id)}
                </div>
                <div className="mt-0.5 text-[13px] leading-relaxed text-muted">
                  {sentenceCase(f.note)}
                </div>
              </li>
            ))}
          </ul>
        )}
      </motion.section>

      {/* 6. Approve */}
      <motion.section
        variants={revealChild}
        id="approve"
        aria-labelledby="approve-heading"
        className="flex flex-wrap items-center justify-between gap-x-10 gap-y-6 rounded-[16px] border border-line bg-panel p-6 sm:p-8"
      >
        <div>
          <h2
            id="approve-heading"
            className="font-display text-[clamp(1.5rem,2.4vw,2.1rem)] leading-tight font-semibold tracking-[-0.025em] text-ink"
          >
            {plan.approved ? (
              <span className="text-grad-ok">This plan is approved.</span>
            ) : (
              <>
                Happy with <span className="text-grad-accent">this plan?</span>
              </>
            )}
          </h2>
          <p className="mt-2 max-w-[62ch] text-[14px] leading-relaxed text-muted">
            {plan.approved
              ? `Approval is saved for ${formatINR(plan.spent)} across ${plan.creators.length} creators. You can still change the budget and approve again.`
              : `Approval saves this ${formatINR(
                  plan.spent
                )} plan across ${plan.creators.length} creators to outputs/plan.json. It does not pay anyone or contact a creator.`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Link
            href="/stress-test"
            className="press inline-flex min-h-[48px] items-center gap-2 rounded-full border border-line px-5 text-[14px] text-ink hover:border-line-strong"
          >
            <ShieldAlert className="h-4 w-4 text-risk" aria-hidden="true" />
            Break it live
          </Link>
          <AnimatePresence mode="wait" initial={false}>
            {plan.approved ? (
              <motion.span
                key="approved"
                initial={reduce ? false : { opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0 }}
                transition={springOrNone(reduce, SPRING.pop)}
                role="status"
                className="inline-flex min-h-[48px] items-center gap-2 rounded-full bg-ok/10 px-5 text-[14px] font-medium text-ok"
              >
                <Check className="h-4 w-4" aria-hidden="true" />
                Approved
              </motion.span>
            ) : (
              <motion.button
                key="approve"
                type="button"
                onClick={onOpenApprove}
                disabled={approving}
                initial={reduce ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="press inline-flex min-h-[48px] items-center rounded-full bg-ink px-6 text-[14px] font-medium text-bg hover:opacity-90 disabled:opacity-50"
              >
                {approving ? "Approving…" : "Approve plan"}
              </motion.button>
            )}
          </AnimatePresence>
        </div>
      </motion.section>

      <AskDrawer
        plan={plan}
        toggles={toggles}
        limits={limits}
        brief={brief}
        onApplyBudget={onApplyBudget}
        openSignal={askSignal}
      />
    </motion.div>
  );
}
