"use client";

import React, { useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Plus } from "lucide-react";
import { DUR, EASE } from "@/lib/motion";

const ITEMS = [
  {
    q: "Where does the data come from?",
    a: "We collected public Bluesky posts with our own script. The dataset holds 1,073 creators and 159,804 posts, collected on 27 December 2026. The result column is the public like count. On any plan date, the planner only sees posts published at least seven days earlier.",
  },
  {
    q: "How does the planner split my budget?",
    a: "It scores each eligible creator by likely views per rupee, then picks creators and post counts with an optimiser. Hard rules apply: at least 4 creators, at most 2 channels above one million followers, at most 3 posts from one creator, and no single creator gets more than 35% of the budget.",
  },
  {
    q: "What does “likely range” mean?",
    a: "It is the middle 80% of 5,000 simulated outcomes for the plan. In testing, the real view count landed inside the range for about 80% of posts. It is an estimate, not a promise.",
  },
  {
    q: "How accurate are the view predictions?",
    a: "On 21,532 test posts, the main model's average error was 0.882 on a log scale, against 0.923 for a simple baseline. For creators the model has never seen, error rises to 0.977–1.029.",
  },
  {
    q: "Can the system be fooled?",
    a: "Sometimes. In 20 test draws, the auditor caught 7.95 of 10 planted faults, against 2.00–2.70 for a simple jump check. Spikes are its weak spot: 1.55 of 3 caught. It caught 3.8 of 4 topic swaps.",
  },
  {
    q: "Does the full system beat a simpler planner?",
    a: "Not clearly. Over five weekly plan dates at ₹10,00,000, the full system brought 46,32,052 actual views. The same planner with all three agents off brought 46,40,304, which is 0.18% more. Both beat the most-followed pick (30,52,470) by about 52%. Agent outputs are rebuilt at each date from older data only.",
  },
  {
    q: "Will it spend my whole budget?",
    a: "Not always. When no creator left clears the rules or the score per rupee, the plan leaves money unspent and shows it at the right end of the bar.",
  },
  {
    q: "What can it not do?",
    a: "It does not know your contract terms, your brand safety rules beyond the brief, or what a creator will do next month. Backtests come from one historical window. Treat the output as a well-checked plan, not a guarantee.",
  },
];

export function Faq() {
  const [open, setOpen] = useState<number | null>(0);
  const reduce = useReducedMotion();

  return (
    <section id="questions" className="border-b border-line">
      <div className="shell py-16 sm:py-20 lg:py-24">
        <div className="grid grid-cols-1 gap-x-12 gap-y-8 lg:grid-cols-12">
          <div className="lg:col-span-4">
            <h2 className="display-lg text-ink">
              Questions, answered <span className="text-grad-accent">plainly.</span>
            </h2>
            <p className="body-text mt-4 max-w-[34ch] text-muted">
              What the tool knows, what it does not, and where its numbers come from.
            </p>
          </div>

          <div className="border-t border-line lg:col-span-8">
            {ITEMS.map((item, i) => {
              const isOpen = open === i;
              const panelId = `faq-panel-${i}`;
              const buttonId = `faq-button-${i}`;
              return (
                <div key={item.q} className="border-b border-line">
                  <h3>
                    <button
                      id={buttonId}
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={panelId}
                      onClick={() => setOpen(isOpen ? null : i)}
                      className="flex min-h-[64px] w-full items-center justify-between gap-6 py-5 text-left"
                    >
                      <span
                        className={`text-[clamp(1.05rem,1.5vw,1.3rem)] leading-snug font-medium tracking-[-0.01em] transition-colors ${
                          isOpen ? "text-grad-accent font-semibold" : "text-ink/85 hover:text-accent"
                        }`}
                      >
                        {item.q}
                      </span>
                      <Plus
                        className={`h-4 w-4 shrink-0 text-muted transition-transform duration-250 ${
                          isOpen ? "rotate-45 text-accent" : ""
                        }`}
                        aria-hidden="true"
                      />
                    </button>
                  </h3>
                  <AnimatePresence initial={false}>
                    {isOpen && (
                      <motion.div
                        id={panelId}
                        role="region"
                        aria-labelledby={buttonId}
                        initial={reduce ? false : { height: 0, opacity: 0 }}
                        animate={{ height: "auto", opacity: 1 }}
                        exit={reduce ? { opacity: 0 } : { height: 0, opacity: 0 }}
                        transition={{ duration: DUR.small, ease: EASE }}
                        className="overflow-hidden"
                      >
                        <p className="body-text max-w-[64ch] pb-6 text-muted">{item.a}</p>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
