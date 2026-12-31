"use client";

import React from "react";
import { Reveal } from "@/components/site/Reveal";

const AGENTS = [
  {
    index: "01",
    name: "Trend Scout",
    question: "Which topics are about to grow?",
    body: "Reads weekly post counts for 72 topic areas and ranks the ones likely to rise over the next four weeks. It adds a growth factor to each creator's score.",
    tone: "text-ok",
    bar: "bg-ok",
    dot: "bg-ok",
    hover: "group-hover:text-ok",
  },
  {
    index: "02",
    name: "Influencer Intel",
    question: "How many views will a post get?",
    body: "Predicts a likely range for every post from the creator's past results, topic and captions. It does not use follower count, so a large channel cannot buy its way in.",
    tone: "text-seg-1",
    bar: "bg-seg-1",
    dot: "bg-seg-1",
    hover: "group-hover:text-seg-1",
  },
  {
    index: "03",
    name: "Campaign Auditor",
    question: "Is this creator's data real?",
    body: "Checks every creator for sudden spikes, posting gaps and topic swaps before money moves. When the risk is high, the creator leaves the plan.",
    tone: "text-risk",
    bar: "bg-risk",
    dot: "bg-risk",
    hover: "group-hover:text-risk",
  },
  {
    index: "04",
    name: "Budget Planner",
    question: "Who gets the money?",
    body: "Picks the creators and post counts with the most likely views per rupee. Hard rules hold: at least 4 creators, at most 3 posts each, at most 35% of the budget to one creator.",
    tone: "text-accent",
    bar: "bg-accent",
    dot: "bg-accent",
    hover: "group-hover:text-accent",
  },
];

/** Real pipeline order, so the rows are numbered. */
export function AgentsSection() {
  return (
    <section id="how" className="border-b border-line">
      <div className="shell py-16 sm:py-20 lg:py-24">
        <Reveal className="grid grid-cols-1 gap-x-10 gap-y-4 lg:grid-cols-12">
          <h2 className="display-lg text-ink lg:col-span-7">
            Four agents, <span className="text-grad-accent">one question each.</span>
          </h2>
          <p className="body-text self-end text-muted lg:col-span-5">
            Each agent checks the campaign on its own. The planner then puts their answers
            together. You can switch any agent off in the planner and see what changes.
          </p>
        </Reveal>

        <ol className="mt-10 border-t border-line sm:mt-14">
          {AGENTS.map((a, i) => (
            <Reveal as="li" key={a.index} delay={i * 0.06} className="group border-b border-line">
              <div className="relative grid grid-cols-1 gap-x-8 gap-y-2 py-7 transition-colors duration-300 sm:grid-cols-12 sm:py-8">
                <span
                  className={`absolute top-0 bottom-0 left-0 w-[2px] origin-top scale-y-0 transition-transform duration-500 group-hover:scale-y-100 ${a.bar}`}
                  aria-hidden="true"
                />
                <span className={`num flex items-center gap-2 text-[13px] sm:col-span-1 sm:pt-1.5 ${a.tone}`}>
                  <span className={`h-1.5 w-1.5 rounded-full ${a.dot}`} aria-hidden="true" />
                  {a.index}
                </span>
                <h3
                  className={`font-display text-[clamp(1.5rem,2.4vw,2.1rem)] leading-[1.05] font-semibold tracking-[-0.02em] text-ink transition-colors duration-300 ${a.hover} sm:col-span-4`}
                >
                  {a.name}
                </h3>
                <p className={`text-[17px] leading-snug sm:col-span-3 sm:pt-1 ${a.tone}`}>
                  {a.question}
                </p>
                <p className="body-text pt-1 text-muted sm:col-span-4">{a.body}</p>
              </div>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  );
}
