"use client";

import React, { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "motion/react";

/**
 * Counts from the previous value to the new one. It answers "what changed?" after
 * the budget or the plan changes. With reduced motion it shows the value at once.
 */
export function CountUp({
  value,
  format,
  duration = 0.5,
  className,
  ariaLabel,
}: {
  value: number;
  format: (v: number) => string;
  duration?: number;
  className?: string;
  ariaLabel?: string;
}) {
  const reduce = useReducedMotion();
  const [shown, setShown] = useState(value);
  const fromRef = useRef(value);

  useEffect(() => {
    const from = fromRef.current;
    const to = value;
    fromRef.current = to;
    if (reduce || from === to) {
      // Set state from a frame callback, not during the effect body.
      const id = requestAnimationFrame(() => setShown(to));
      return () => cancelAnimationFrame(id);
    }
    let raf = 0;
    const started = performance.now();
    const total = Math.max(1, duration * 1000);
    const tick = (now: number) => {
      const t = Math.min(1, (now - started) / total);
      const eased = 1 - Math.pow(1 - t, 3);
      setShown(from + (to - from) * eased);
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, reduce, duration]);

  return (
    <span className={className} aria-label={ariaLabel}>
      {format(shown)}
    </span>
  );
}
