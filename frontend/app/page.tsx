import React from "react";
import { SiteHeader } from "@/components/site/SiteHeader";
import { Hero } from "@/components/landing/Hero";
import { DotStory } from "@/components/landing/DotStory";
import { AgentsSection } from "@/components/landing/AgentsSection";
import { ResultsSection } from "@/components/landing/ResultsSection";
import { Faq } from "@/components/landing/Faq";
import { FinalCta } from "@/components/landing/FinalCta";
import { SiteFooter } from "@/components/site/SiteFooter";
import { DATASET } from "@/lib/examplePlans";
import { formatNumber } from "@/lib/format";

const FIGURES = [
  {
    value: formatNumber(DATASET.creators),
    label: "public YouTube channels",
    note: "Every one is scored before the planner picks anyone.",
  },
  {
    value: formatNumber(DATASET.posts),
    label: "posts from 2025 to 2026",
    note: "Views, topics and captions for each post.",
  },
  {
    value: formatNumber(DATASET.topics),
    label: "topic areas",
    note: "Trend Scout ranks them every week.",
  },
  {
    value: formatNumber(DATASET.unseen_creators),
    label: "creators held back for testing",
    note: "The models never train on them, so we can test on new faces.",
  },
];

export default function LandingPage() {
  return (
    <>
      <SiteHeader />
      <main id="main">
        <Hero />
        <DotStory />

        {/* Dataset figures: a thin-ruled row, no cards */}
        <section id="data" className="border-b border-line">
          <div className="shell py-16 sm:py-20 lg:py-24">
            <div className="grid grid-cols-1 gap-x-10 gap-y-4 lg:grid-cols-12">
              <h2 className="display-lg text-ink lg:col-span-7">The data behind the plan.</h2>
              <p className="body-text self-end text-muted lg:col-span-5">
                One snapshot of public YouTube data. Training ends on 7 August 2026 and the final
                test window runs from 2 October to 27 November 2026.
              </p>
            </div>

            <dl className="mt-10 grid grid-cols-2 gap-x-8 gap-y-8 border-t border-line pt-8 sm:mt-14 lg:grid-cols-4">
              {FIGURES.map((f) => (
                <div key={f.label} className="flex flex-col">
                  <dt className="sr-only">{f.label}</dt>
                  <dd>
                    <span className="font-display num block text-[clamp(2.4rem,4.6vw,4.2rem)] leading-[0.95] font-semibold tracking-[-0.035em] text-ink">
                      {f.value}
                    </span>
                    <span className="mt-2 block text-[15px] text-ink/90">{f.label}</span>
                    <span className="mt-1.5 block max-w-[28ch] text-[13px] leading-relaxed text-muted-2">
                      {f.note}
                    </span>
                  </dd>
                </div>
              ))}
            </dl>

            <p className="mt-10 max-w-[70ch] text-[13px] leading-relaxed text-muted-2">
              Collected on 27 December 2026. On any plan date the planner only sees posts published
              seven or more days earlier. Follower counts are never inputs to the view model.
            </p>
          </div>
        </section>

        <AgentsSection />
        <ResultsSection />
        <Faq />
        <FinalCta />
      </main>
      <SiteFooter />
    </>
  );
}
