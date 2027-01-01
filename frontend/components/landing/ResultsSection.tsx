"use client";

import React from "react";
import Link from "next/link";
import { Reveal } from "@/components/site/Reveal";
import { formatNumber } from "@/lib/format";

/**
 * Every number here is copied from the saved evaluation files:
 * - planner backtest: d_planner.backtest_5_dates(1000000) (5 dates, ₹10,00,000;
 *   agent outputs rebuilt at each date, see walkforward.py)
 * - auditor: AUDIT/evaluation_and_config.json final_eval_20_draws (20 draws x 10 faults)
 * - view model: ML/evaluation_and_config.json final_test + bootstrap_main
 * - trend: a_trend.backtest_5_dates (top 10 of each date)
 */
const GAINS = [
  {
    stat: "+51.7%",
    tone: "text-grad-ok",
    title: "More actual views than picking the most-followed creators",
    body: "Across five weekly plan dates at ₹10,00,000, the planner's picks brought 46,32,052 actual views. The most-followed pick brought 30,52,470. Agent outputs are rebuilt at each plan date from older data only.",
  },
  {
    stat: "7.95 / 10",
    tone: "text-grad-accent",
    title: "Planted faults caught by the auditor",
    body: "Across 20 test draws of 10 faults each, the auditor caught 7.95 on average. A simple jump check caught 2.00–2.70.",
  },
  {
    stat: "0.882",
    tone: "text-grad-accent",
    title: "Average view-prediction error, against 0.923 for the baseline",
    body: "Measured on 21,532 test posts. The likely range held for 80.1% of them, close to the 80% target.",
  },
  {
    stat: "4.6 / 10",
    tone: "text-grad-warm",
    title: "Trend picks that landed in the fastest-growing fifth",
    body: "The top 10 predicted topics, checked on five dates. Last month's ranking managed 1.0 of 10; random picks would get about 2.0.",
  },
];

const WEAK = [
  {
    title: "The extra agents did not beat a simpler planner",
    body: `With all three agents off, the same planner brought ${formatNumber(
      4_640_304
    )} actual views over the five dates, against ${formatNumber(
      4_632_052
    )} with every agent on. Over nine weekly dates the two totals also stay within 0.07% of each other.`,
  },
  {
    title: "New creators are harder to predict",
    body: "Error was 0.873 for creators the model knows. On 89 creators held out of training it rose to 0.977, and 1.029 when only their last three posts were visible.",
  },
  {
    title: "Spikes slip past the auditor",
    body: "It caught 1.55 of 3 planted spikes, against 2.6 of 3 posting gaps and 3.8 of 4 topic swaps. Sudden spikes are its weakest fault.",
  },
  {
    title: "Trend calls are still noisy",
    body: "4.6 of 10 is better than random and better than last month's list, and it is still wrong more often than right.",
  },
];

export function ResultsSection() {
  return (
    <section id="results" className="border-b border-line">
      <div className="shell py-16 sm:py-20 lg:py-24">
        <div className="grid grid-cols-1 gap-x-12 gap-y-12 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <Reveal>
              <h2 className="display-lg text-ink">
                <span className="text-grad-ok">What holds up.</span>
              </h2>
              <p className="body-text mt-4 max-w-[52ch] text-muted">
                Backtests use only data that was available on each plan date. These are historical
                results, not a forecast.
              </p>
            </Reveal>

            <ul className="mt-8">
              {GAINS.map((g, i) => (
                <Reveal
                  as="li"
                  key={g.stat}
                  delay={i * 0.05}
                  className="grid grid-cols-1 gap-x-6 gap-y-1 border-t border-line py-6 sm:grid-cols-12"
                >
                  <span
                    className={`font-display num text-[clamp(1.9rem,3vw,2.6rem)] leading-none font-semibold tracking-[-0.03em] sm:col-span-4 ${g.tone}`}
                  >
                    {g.stat}
                  </span>
                  <div className="sm:col-span-8">
                    <h3 className="text-[16px] leading-snug font-medium text-ink">{g.title}</h3>
                    <p className="body-text mt-1.5 text-muted">{g.body}</p>
                  </div>
                </Reveal>
              ))}
            </ul>
          </div>

          <Reveal delay={0.1} className="lg:col-span-5">
            <div className="rounded-[16px] border border-line bg-panel p-6 sm:p-8 lg:sticky lg:top-24">
              <div className="flex items-center gap-2.5">
                <span className="dot-live h-1.5 w-1.5 rounded-full bg-risk text-risk" aria-hidden="true" />
                <h2 className="display-md text-grad-warm">What doesn&apos;t.</h2>
              </div>
              <ul className="mt-6 space-y-5">
                {WEAK.map((w) => (
                  <li key={w.title} className="group border-t border-line pt-5 first:border-0 first:pt-0">
                    <h3 className="text-[15px] leading-snug font-medium text-ink transition-colors group-hover:text-risk">
                      {w.title}
                    </h3>
                    <p className="body-text mt-1.5 text-muted">{w.body}</p>
                  </li>
                ))}
              </ul>
              <Link
                href="/analytics"
                className="press mt-7 inline-flex min-h-[44px] items-center rounded-full border border-line px-5 text-[14px] text-ink hover:border-accent hover:text-accent"
              >
                Read the full model analysis
              </Link>
            </div>
          </Reveal>
        </div>
      </div>
    </section>
  );
}
