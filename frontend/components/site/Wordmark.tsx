import Link from "next/link";
import { SEGMENT_COLORS } from "@/lib/money";

/** Wordmark: three money-bar slices and the product name. */
export function Wordmark({
  href = "/",
  className = "",
  label = "Spend it right — home",
}: {
  href?: string;
  className?: string;
  label?: string;
}) {
  return (
    <Link
      href={href}
      aria-label={label}
      className={`inline-flex min-h-[44px] items-center gap-2.5 rounded-md ${className}`}
    >
      <svg width="28" height="15" viewBox="0 0 28 15" aria-hidden="true" className="shrink-0">
        <rect x="0" y="0" width="11" height="15" rx="3" fill={SEGMENT_COLORS[0]} />
        <rect x="12.5" y="0" width="7.5" height="15" rx="3" fill={SEGMENT_COLORS[2]} />
        <rect x="21.5" y="0" width="6.5" height="15" rx="3" fill={SEGMENT_COLORS[3]} />
      </svg>
      <span className="font-display text-[19px] leading-none font-semibold tracking-[-0.025em] whitespace-nowrap text-ink">
        spend it right
      </span>
    </Link>
  );
}
