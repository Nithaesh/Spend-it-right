"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { CornerDownLeft, RefreshCw, Search } from "lucide-react";
import { Wordmark } from "@/components/site/Wordmark";
import { fetchHealth } from "@/lib/api";
import { DUR, EASE, SPRING, springOrNone } from "@/lib/motion";

export interface PaletteItem {
  id: string;
  label: string;
  hint?: string;
  group?: string;
  run: () => void;
}

const PAGE_ITEMS: PaletteItem[] = [
  { id: "page-plan", label: "Plan a campaign", hint: "/plan", group: "Pages", run: () => {} },
  { id: "page-analytics", label: "Model analysis", hint: "/analytics", group: "Pages", run: () => {} },
  { id: "page-stress", label: "Stress test", hint: "/stress-test", group: "Pages", run: () => {} },
  { id: "page-home", label: "Landing page", hint: "/", group: "Pages", run: () => {} },
];

const PAGE_ROUTES: Record<string, string> = {
  "page-plan": "/plan",
  "page-analytics": "/analytics",
  "page-stress": "/stress-test",
  "page-home": "/",
};

type Status = "checking" | "live" | "offline";

/** Top bar for the app pages: wordmark, primary links, backend status, Cmd/Ctrl+K palette. */
export function AppNav({ paletteItems = [] }: { paletteItems?: PaletteItem[] }) {
  const pathname = usePathname();
  const router = useRouter();
  const reduce = useReducedMotion();

  const [status, setStatus] = useState<Status>("checking");
  const [healthNote, setHealthNote] = useState<string>("");
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const check = useCallback(async (signal?: AbortSignal) => {
    setStatus("checking");
    try {
      const h = await fetchHealth(signal);
      if (signal?.aborted) return;
      setStatus("live");
      setHealthNote(
        `${h.n_creators.toLocaleString("en-IN")} creators · ${h.llm.configured ? h.llm.model : "rule fallback"}`
      );
    } catch {
      if (signal?.aborted) return;
      setStatus("offline");
      setHealthNote("");
    }
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    // Set state only after the request settles, never during the effect body.
    fetchHealth(ctrl.signal)
      .then((h) => {
        if (ctrl.signal.aborted) return;
        setStatus("live");
        setHealthNote(
          `${h.n_creators.toLocaleString("en-IN")} creators · ${
            h.llm.configured ? h.llm.model : "rule fallback"
          }`
        );
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setStatus("offline");
      });
    const onOffline = () => setStatus("offline");
    const onOnline = () => check();
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    return () => {
      ctrl.abort();
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
    };
  }, [check]);

  const items: PaletteItem[] = useMemo(
    () => [
      ...PAGE_ITEMS.map((it) => ({ ...it, run: () => router.push(PAGE_ROUTES[it.id] ?? "/") })),
      ...paletteItems,
    ],
    [paletteItems, router]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter((it) =>
      `${it.label} ${it.hint ?? ""} ${it.group ?? ""}`.toLowerCase().includes(q)
    );
  }, [items, query]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((v) => !v);
        setQuery("");
        setIndex(0);
      } else if (e.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (open) {
      const t = window.setTimeout(() => inputRef.current?.focus(), 30);
      return () => window.clearTimeout(t);
    }
  }, [open]);

  function runItem(item: PaletteItem | undefined) {
    if (!item) return;
    setOpen(false);
    setQuery("");
    item.run();
  }

  const navLinks = [
    { label: "Plan", href: "/plan" },
    { label: "Analytics", href: "/analytics" },
    { label: "Stress test", href: "/stress-test" },
  ];

  return (
    <>
      <header className="sticky top-0 z-40 border-b border-line bg-bg">
        <div className="shell flex h-[60px] items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-7 lg:gap-9">
            <Wordmark className="shrink-0" />
            <nav aria-label="Main" className="hidden items-center gap-1 md:flex sm:gap-2">
              {navLinks.map((l) => {
                const active = pathname === l.href;
                return (
                  <Link
                    key={l.href}
                    href={l.href}
                    aria-current={active ? "page" : undefined}
                    className={`relative inline-flex min-h-[44px] items-center rounded-md px-2.5 text-[14px] transition-colors sm:px-3 ${
                      active ? "text-ink" : "text-muted hover:text-ink"
                    }`}
                  >
                    {l.label}
                    {active && (
                      <motion.span
                        layoutId="appnav-active"
                        className="absolute inset-x-2.5 -bottom-[11px] h-[2px] rounded-full bg-accent sm:inset-x-3"
                        transition={springOrNone(reduce, SPRING.pop)}
                      />
                    )}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <div
              className="hidden items-center gap-2 rounded-full border border-line px-3 py-1.5 text-[12px] text-muted lg:inline-flex"
              title={healthNote || undefined}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  status === "live" ? "bg-ok" : status === "offline" ? "bg-excluded" : "bg-muted-2"
                }`}
                aria-hidden="true"
              />
              <span className={status === "offline" ? "text-excluded" : ""}>
                {status === "live" ? "API live" : status === "offline" ? "API offline" : "Checking API"}
              </span>
              {status === "offline" && (
                <button
                  type="button"
                  onClick={() => check()}
                  className="ml-0.5 text-ink underline-offset-2 hover:underline"
                >
                  Retry
                </button>
              )}
              {status === "checking" && (
                <RefreshCw className="h-3 w-3 animate-spin" aria-hidden="true" />
              )}
            </div>

            <button
              type="button"
              onClick={() => {
                setOpen(true);
                setQuery("");
                setIndex(0);
              }}
              className="press inline-flex min-h-[44px] items-center gap-2 rounded-full border border-line px-3 text-[13px] text-muted hover:border-line-strong hover:text-ink sm:px-3.5"
              aria-label="Open command palette"
            >
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Jump to</span>
              <kbd className="hidden rounded border border-line px-1.5 py-0.5 text-[11px] text-muted-2 sm:inline">
                ⌘K
              </kbd>
            </button>
          </div>
        </div>

        {/* Mobile: a second row keeps the wordmark and the links readable at 360px */}
        <nav
          aria-label="Main mobile"
          className="shell flex h-[44px] items-center gap-6 border-t border-line md:hidden"
        >
          {navLinks.map((l) => {
            const active = pathname === l.href;
            return (
              <Link
                key={l.href}
                href={l.href}
                aria-current={active ? "page" : undefined}
                className={`inline-flex h-full items-center border-b-2 text-[14px] whitespace-nowrap transition-colors ${
                  active ? "border-accent text-ink" : "border-transparent text-muted"
                }`}
              >
                {l.label}
              </Link>
            );
          })}
        </nav>
      </header>

      <AnimatePresence>
        {open && (
          <motion.div
            key="palette"
            className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[12vh]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: DUR.micro, ease: EASE }}
          >
            <div
              className="absolute inset-0 bg-black/65"
              onClick={() => setOpen(false)}
              aria-hidden="true"
            />
            <motion.div
              role="dialog"
              aria-modal="true"
              aria-label="Command palette"
              initial={reduce ? false : { opacity: 0, y: -8, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={reduce ? { opacity: 0 } : { opacity: 0, y: -6, scale: 0.98 }}
              transition={springOrNone(reduce, SPRING.pop)}
              className="relative z-10 w-full max-w-[560px] overflow-hidden rounded-[14px] border border-line-strong bg-panel shadow-[0_28px_70px_rgba(0,0,0,0.6)]"
            >
              <div className="flex items-center gap-3 border-b border-line px-4">
                <Search className="h-4 w-4 shrink-0 text-muted-2" aria-hidden="true" />
                <input
                  ref={inputRef}
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setIndex(0);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "ArrowDown") {
                      e.preventDefault();
                      setIndex((i) => Math.min(filtered.length - 1, i + 1));
                    } else if (e.key === "ArrowUp") {
                      e.preventDefault();
                      setIndex((i) => Math.max(0, i - 1));
                    } else if (e.key === "Enter") {
                      e.preventDefault();
                      runItem(filtered[index]);
                    }
                  }}
                  placeholder="Jump to a page or run an action…"
                  aria-label="Search pages and actions"
                  className="min-h-[52px] w-full bg-transparent text-[15px] text-ink outline-none placeholder:text-muted-2"
                />
                <kbd className="rounded border border-line px-1.5 py-0.5 text-[11px] text-muted-2">esc</kbd>
              </div>

              <div className="max-h-[52vh] overflow-y-auto p-2" role="listbox" aria-label="Results">
                {filtered.length === 0 && (
                  <div className="px-3 py-8 text-center text-[14px] text-muted">
                    Nothing matches “{query}”. Try “budget” or “example”.
                  </div>
                )}
                {filtered.map((it, i) => (
                  <button
                    key={it.id}
                    type="button"
                    role="option"
                    aria-selected={i === index}
                    onPointerMove={() => setIndex(i)}
                    onClick={() => runItem(it)}
                    className={`flex min-h-[44px] w-full items-center justify-between gap-4 rounded-[8px] px-3 text-left text-[14px] transition-colors ${
                      i === index ? "bg-panel-2 text-ink" : "text-muted hover:text-ink"
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-3">
                      {it.group && it.group !== "Pages" && (
                        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                      )}
                      <span className="truncate">{it.label}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2 text-[12px] text-muted-2">
                      {it.hint}
                      {i === index && <CornerDownLeft className="h-3 w-3" aria-hidden="true" />}
                    </span>
                  </button>
                ))}
              </div>

              <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-[12px] text-muted-2">
                <span>↑ ↓ to move, Enter to run</span>
                <span>{filtered.length} results</span>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
