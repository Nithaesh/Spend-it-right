"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Menu, X } from "lucide-react";
import { Wordmark } from "@/components/site/Wordmark";
import { DUR, EASE } from "@/lib/motion";

const LINKS = [
  { label: "How it works", href: "/#how" },
  { label: "Results", href: "/#results" },
  { label: "The data", href: "/#data" },
  { label: "Questions", href: "/#questions" },
];

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  const reduce = useReducedMotion();

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-bg">
      <div className="shell flex h-[64px] items-center justify-between gap-4">
        <Wordmark />

        <nav aria-label="Landing sections" className="hidden items-center gap-7 md:flex">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className="text-[14px] text-muted transition-colors duration-200 hover:text-ink"
            >
              {l.label}
            </Link>
          ))}
        </nav>

        <div className="flex items-center gap-2">
          <Link
            href="/plan"
            className="press hidden min-h-[44px] items-center rounded-full bg-ink px-5 text-[14px] font-medium text-bg hover:opacity-90 sm:inline-flex"
          >
            Plan a campaign
          </Link>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            aria-controls="mobile-menu"
            aria-label={open ? "Close menu" : "Open menu"}
            className="press flex h-11 w-11 items-center justify-center rounded-full border border-line text-ink md:hidden"
          >
            {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </div>
      </div>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            id="mobile-menu"
            key="menu"
            initial={reduce ? false : { height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={reduce ? { opacity: 0 } : { height: 0, opacity: 0 }}
            transition={{ duration: DUR.small, ease: EASE }}
            className="overflow-hidden border-t border-line bg-bg md:hidden"
          >
            <nav aria-label="Landing sections" className="shell flex flex-col py-3">
              {LINKS.map((l) => (
                <Link
                  key={l.href}
                  href={l.href}
                  onClick={() => setOpen(false)}
                  className="flex min-h-[44px] items-center border-b border-line text-[15px] text-muted last:border-0 hover:text-ink"
                >
                  {l.label}
                </Link>
              ))}
              <Link
                href="/plan"
                onClick={() => setOpen(false)}
                className="press mt-3 inline-flex min-h-[44px] items-center justify-center rounded-full bg-ink px-5 text-[15px] font-medium text-bg"
              >
                Plan a campaign
              </Link>
            </nav>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}
