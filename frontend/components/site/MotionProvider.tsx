"use client";

import React from "react";
import { MotionConfig } from "motion/react";
import { EASE } from "@/lib/motion";

/**
 * Global motion policy: respect the OS "reduce motion" setting for every
 * motion component (transform and layout animations are disabled; opacity
 * and colour changes still run). The default transition uses our ease.
 */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user" transition={{ duration: 0.4, ease: EASE }}>
      {children}
    </MotionConfig>
  );
}
