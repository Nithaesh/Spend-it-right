"use client";

import React from "react";
import { motion, useReducedMotion } from "motion/react";
import { EASE, pageEnter } from "@/lib/motion";

export default function Template({ children }: { children: React.ReactNode }) {
  const reduce = useReducedMotion();
  return (
    <motion.div
      variants={pageEnter}
      initial={reduce ? "show" : "hidden"}
      animate="show"
      transition={{ duration: 0.35, ease: EASE }}
      className="min-h-screen"
    >
      {children}
    </motion.div>
  );
}
