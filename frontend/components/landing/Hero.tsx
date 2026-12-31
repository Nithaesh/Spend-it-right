"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { MoneyBar } from "@/components/money/MoneyBar";
import { CountUp } from "@/components/money/CountUp";
import {
  DATASET,
  DEFAULT_PLAN_INDEX,
  EXAMPLE_PLANS,
  planPosts,
  planToSegments,
} from "@/lib/examplePlans";
import { formatINR, formatNumber } from "@/lib/format";

const HEADLINE = [
  "Spend your creator",
  "budget with",
  "your eyes open.",
];

export function Hero() {
  const [index, setIndex] = useState(DEFAULT_PLAN_INDEX);
  const plan = EXAMPLE_PLANS[index] ?? EXAMPLE_PLANS[0];
  const segments = useMemo(() => planToSegments(plan), [plan]);
  const posts = planPosts(plan);

  return (
    <section className="ambient overflow-hidden border-b border-line">
      <div className="shell pt-12 pb-14 sm:pt-16 lg:pt-20 lg:pb-20">
        <div className="grid grid-cols-1 gap-x-10 gap-y-8 lg:grid-cols-12 lg:items-end">
          <h1 className="display-xl text-ink lg:col-span-8">
            {HEADLINE.map((line, i) => (
              <span
                key={line}
                className="hero-line"
                style={{ animationDelay: `${i * 90}ms` }}
              >
                <span style={{ animationDelay: `${i * 90}ms` }}>
                  {i === HEADLINE.length - 1 ? (
                    <span className="text-grad-accent text-grad-shine">{line}</span>
                  ) : (
                    line
                  )}
                </span>
              </span>
            ))}
          </h1>

          <div className="hero-fade lg:col-span-4 lg:pb-1">
            <p className="lead max-w-[38ch] text-muted">
              Four AI agents check trends, audit creator data and predict views. Then they
              decide how much of your budget goes to each creator, <span className="text-ink">before you pay anyone.</span>
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href="/plan"
                className="press inline-flex min-h-[48px] items-center rounded-full bg-ink px-6 text-[15px] font-medium text-bg hover:opacity-90"
              >
                Plan a campaign
              </Link>
              <Link
                href="#how"
                className="press inline-flex min-h-[48px] items-center rounded-full border border-line px-6 text-[15px] text-ink hover:border-line-strong"
              >
                See how it works
              </Link>
            </div>
            <p className="num mt-5 text-[13px] text-muted-2">
              Built on {formatNumber(DATASET.creators)} public YouTube channels and{" "}
              {formatNumber(DATASET.posts)} posts.
            </p>
          </div>
        </div>

        {/* Example plan: the signature money bar, driven by real planner output. */}
        <div className="hero-rise mt-12 rounded-[16px] border border-line bg-panel p-5 sm:mt-16 sm:p-7 lg:p-8">
          <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
            <div>
              <div className="flex items-center gap-2.5">
                <span className="dot-live h-1.5 w-1.5 rounded-full bg-accent text-accent" aria-hidden="true" />
                <span className="text-[13px] text-muted">Example plan</span>
              </div>
              <p className="mt-1.5 text-[14px] text-muted-2">
                Sunscreen brief, planned by the real tool at nine budgets.
              </p>
            </div>
            <div className="flex items-baseline gap-3 whitespace-nowrap">
              <span className="text-[13px] text-muted">Budget</span>
              <CountUp
                value={plan.budget}
                format={(v) => formatINR(v)}
                className="font-display num text-[28px] leading-none font-semibold tracking-[-0.02em] text-ink sm:text-[40px]"
                ariaLabel={`Budget ${formatINR(plan.budget)}`}
              />
            </div>
          </div>

          <div className="mt-6">
            <MoneyBar
              budget={plan.budget}
              segments={segments}
              spent={plan.spent}
              remaining={plan.remaining}
              size="lg"
              resetKey={plan.budget}
            />
          </div>

          <div className="mt-7 grid grid-cols-1 gap-x-10 gap-y-6 border-t border-line pt-6 lg:grid-cols-12 lg:items-end">
            <dl className="num grid grid-cols-2 gap-x-6 gap-y-4 text-[14px] sm:grid-cols-4 lg:col-span-7">
              <div>
                <dt className="text-[13px] text-muted-2">Creators backed</dt>
                <dd className="mt-1 text-ink">
                  <span className="font-medium text-accent">{plan.creators.length}</span> of{" "}
                  {formatNumber(DATASET.creators)}
                </dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-2">Posts planned</dt>
                <dd className="mt-1 text-ink">{posts}</dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-2">Likely views</dt>
                <dd className="text-grad-accent mt-1 font-medium">
                  {formatNumber(plan.total.low)}–{formatNumber(plan.total.high)}
                </dd>
              </div>
              <div>
                <dt className="text-[13px] text-muted-2">Unspent</dt>
                <dd className={`mt-1 ${plan.remaining > 0 ? "text-risk" : "text-ok"}`}>
                  {formatINR(plan.remaining)}
                </dd>
              </div>
            </dl>

            <div className="lg:col-span-5">
              <label
                htmlFor="example-budget"
                className="flex items-baseline justify-between text-[13px] text-muted"
              >
                <span>Try another budget</span>
                <span className="num text-muted-2">9 plans</span>
              </label>
              <input
                id="example-budget"
                type="range"
                min={0}
                max={EXAMPLE_PLANS.length - 1}
                step={1}
                value={index}
                onChange={(e) => setIndex(Number(e.target.value))}
                aria-valuetext={`${formatINR(plan.budget)}: ${plan.creators.length} creators, likely ${formatNumber(
                  plan.total.low
                )} to ${formatNumber(plan.total.high)} views`}
                className="budget-slider mt-1"
              />
              <div className="num flex justify-between text-[12px] text-muted-2">
                <span>{formatINR(EXAMPLE_PLANS[0].budget)}</span>
                <span>{formatINR(EXAMPLE_PLANS[EXAMPLE_PLANS.length - 1].budget)}</span>
              </div>
            </div>
          </div>

          <p className="mt-5 text-[13px] leading-relaxed text-muted-2">
            The bar is the whole budget. Each slice is one creator, sized by what they cost.{" "}
            {plan.remaining > 0
              ? `${formatINR(plan.remaining)} stays unspent: at this budget no other creator in the pool clears the planner's rules.`
              : "At this budget the plan uses every rupee."}
          </p>
        </div>
      </div>
    </section>
  );
}
