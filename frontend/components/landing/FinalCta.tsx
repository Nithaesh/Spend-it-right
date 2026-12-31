import React from "react";
import Link from "next/link";
import { Reveal } from "@/components/site/Reveal";

export function FinalCta() {
  return (
    <section className="ambient overflow-hidden border-b border-line">
      <div className="shell grid grid-cols-1 gap-x-10 gap-y-8 py-16 sm:py-20 lg:grid-cols-12 lg:items-end lg:py-24">
        <Reveal as="div" className="lg:col-span-7">
          <h2 className="display-lg text-ink">
            See what your next budget
            <br />
            <span className="text-grad-accent text-grad-shine">could buy.</span>
          </h2>
        </Reveal>
        <Reveal delay={0.08} as="div" className="lg:col-span-5">
          <p className="body-text max-w-[42ch] text-muted">
            Describe the campaign in one sentence. The planner returns a mix, the likely range,
            and the reasons for every pick in about ten seconds.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              href="/plan"
              className="btn-accent inline-flex min-h-[48px] items-center rounded-full px-6 text-[15px] font-medium"
            >
              Plan a campaign
            </Link>
            <Link
              href="/stress-test"
              className="press inline-flex min-h-[48px] items-center rounded-full border border-line px-6 text-[15px] text-ink hover:border-risk hover:text-risk"
            >
              Stress-test a plan
            </Link>
          </div>
        </Reveal>
      </div>
    </section>
  );
}
