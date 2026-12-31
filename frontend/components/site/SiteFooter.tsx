import React from "react";
import Link from "next/link";
import { Wordmark } from "@/components/site/Wordmark";

const PRODUCT_LINKS = [
  { label: "Plan a campaign", href: "/plan" },
  { label: "Model analysis", href: "/analytics" },
  { label: "Stress test", href: "/stress-test" },
];

/**
 * Contact and legal text are placeholders until the owners send the real words.
 * They are marked as placeholders on purpose. Do not invent them.
 */
export function SiteFooter() {
  return (
    <footer className="border-t border-line">
      <div className="shell grid grid-cols-1 gap-x-10 gap-y-8 py-12 md:grid-cols-12 md:py-16">
        <div className="md:col-span-4">
          <Wordmark />
          <p className="mt-3 max-w-[34ch] text-[14px] leading-relaxed text-muted">
            A planning tool for brand teams that spend INR budgets on social media creators.
          </p>
        </div>

        <nav aria-label="Product" className="md:col-span-3">
          <h2 className="text-[13px] font-medium text-muted-2">Product</h2>
          <ul className="mt-3 space-y-1">
            {PRODUCT_LINKS.map((l) => (
              <li key={l.href}>
                <Link
                  href={l.href}
                  className="inline-flex min-h-[36px] items-center text-[15px] text-ink/90 transition-colors hover:text-accent"
                >
                  {l.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <div className="md:col-span-2">
          <h2 className="text-[13px] font-medium text-muted-2">Contact</h2>
          <p className="mt-3 text-[14px] leading-relaxed text-muted">
            <span
              className="rounded border border-dashed border-line-strong px-1.5 py-0.5 text-muted"
              title="Placeholder. The real contact text has not been provided yet."
            >
              [Contact details]
            </span>
          </p>
        </div>

        <div className="md:col-span-3">
          <h2 className="text-[13px] font-medium text-muted-2">Legal</h2>
          <p className="mt-3 text-[14px] leading-relaxed text-muted">
            <span
              className="rounded border border-dashed border-line-strong px-1.5 py-0.5 text-muted"
              title="Placeholder. The real legal text has not been provided yet."
            >
              [Legal text]
            </span>
          </p>
        </div>
      </div>
      <div className="shell flex flex-col gap-1 border-t border-line py-5 text-[13px] text-muted-2 sm:flex-row sm:items-center sm:justify-between">
        <span>Spend it right</span>
        <span>Ranges are estimates from historical data, not a promise of results.</span>
      </div>
    </footer>
  );
}
