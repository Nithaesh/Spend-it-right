"use client";

import React from "react";
import { motion, useReducedMotion } from "motion/react";

const TAGS = {
  div: motion.div,
  section: motion.section,
  li: motion.li,
  ul: motion.ul,
  ol: motion.ol,
  span: motion.span,
} as const;

/**
 * Fade and lift content when it scrolls into view. Runs once per element.
 * With reduced motion the content renders as a plain tag, visible at once.
 */
export function Reveal({
  children,
  as = "div",
  delay = 0,
  y = 26,
  className,
}: {
  children: React.ReactNode;
  as?: keyof typeof TAGS;
  delay?: number;
  y?: number;
  className?: string;
}) {
  const reduce = useReducedMotion();
  const Tag = TAGS[as];
  if (reduce) {
    const Plain = as;
    return <Plain className={className}>{children}</Plain>;
  }
  return (
    <Tag
      className={className}
      initial={{ opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "0px 0px -10% 0px" }}
      transition={{ duration: 0.65, ease: [0.16, 1, 0.3, 1], delay }}
    >
      {children}
    </Tag>
  );
}
