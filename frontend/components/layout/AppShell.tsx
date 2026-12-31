"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  BookOpen,
  Command,
  Compass,
  LayoutGrid,
  Menu,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";
import { fetchHealth } from "@/lib/api";
import type { HealthResponse } from "@/types/campaign";

const NAV_GROUPS: Array<{
  label: string;
  items: Array<{ label: string; href: string; icon: typeof Compass }>;
}> = [
  {
    label: "Platform",
    items: [
      { label: "Dashboard", href: "/", icon: Compass },
      { label: "Portfolio", href: "/#portfolio", icon: LayoutGrid },
      { label: "Analysis & reports", href: "/analytics", icon: BarChart3 },
      { label: "Break it live", href: "/stress-test", icon: ShieldAlert },
    ],
  },
];

const ALL_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

const CHANGELOG = [
  { label: "Creator names from lookup", href: "/#portfolio" },
  { label: "80% range planner", href: "/" },
  { label: "Fault injection lab", href: "/stress-test" },
];

export function AppShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState("");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [offline, setOffline] = useState(false);
  const [checking, setChecking] = useState(false);

  async function checkBackend() {
    setChecking(true);
    try {
      const h = await fetchHealth();
      setHealth(h);
      setOffline(false);
    } catch {
      setOffline(true);
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((h) => {
        if (!active) return;
        setHealth(h);
        setOffline(false);
      })
      .catch(() => {
        if (active) setOffline(true);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setCmdOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const filteredNav = ALL_ITEMS.filter((item) =>
    item.label.toLowerCase().includes(cmdQuery.toLowerCase())
  );

  const SidebarContent = (
    <div className="flex flex-col h-full bg-[#0C0D0E] border-r border-line w-[248px] select-none">
      {/* Brand row */}
      <div className="px-4 pt-5 pb-3 flex items-center justify-between">
        <Link
          href="/"
          onClick={() => setMobileOpen(false)}
          className="flex items-center gap-2 min-w-0"
          aria-label="Spend It Right home"
        >
          <span className="w-6 h-6 rounded-[7px] bg-ink text-paper flex items-center justify-center font-mono text-[10px] font-semibold shrink-0">
            S
          </span>
          <span className="text-[13px] font-medium text-ink truncate">Spend It Right</span>
        </Link>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden p-1 text-ink-3 hover:text-ink"
          aria-label="Close navigation"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Search */}
      <div className="px-3 pb-4">
        <button
          onClick={() => setCmdOpen(true)}
          className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg bg-surface border border-line text-[13px] text-ink-3 hover:text-ink-2 hover:border-line-strong transition-colors"
        >
          <Search className="w-3.5 h-3.5 shrink-0" />
          <span className="flex-1 text-left">Search</span>
          <kbd className="flex items-center gap-0.5 text-[10px] font-mono text-ink-3">
            <Command className="w-2.5 h-2.5" />K
          </kbd>
        </button>
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-3 py-1 space-y-6 overflow-y-auto" aria-label="Main navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="px-2.5 pb-2 text-[11px] font-medium text-ink-3">{group.label}</div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = item.href === "/" ? pathname === "/" : pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    className={`flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13px] transition-colors ${
                      active
                        ? "bg-surface-2 text-ink font-medium"
                        : "text-ink-2 hover:text-ink hover:bg-surface/70"
                    }`}
                  >
                    <Icon
                      className={`w-4 h-4 shrink-0 ${active ? "text-ink" : "text-ink-3"}`}
                      strokeWidth={1.75}
                    />
                    <span className="truncate">{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        ))}

        <div>
          <div className="px-2.5 pb-2 text-[11px] font-medium text-ink-3">System</div>
          <div className="rounded-xl border border-line bg-surface px-3 py-2.5 space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="flex items-center gap-2 font-medium">
                <span
                  className={`w-1.5 h-1.5 rounded-full ${offline ? "bg-bad" : "bg-ok"}`}
                  aria-hidden="true"
                />
                <span className={offline ? "text-bad" : "text-ink"}>
                  {offline ? "API offline" : "API live"}
                </span>
              </span>
              <button
                onClick={checkBackend}
                disabled={checking}
                className="text-ink-3 hover:text-ink"
                aria-label="Recheck backend status"
              >
                <RefreshCw className={`w-3 h-3 ${checking ? "animate-spin" : ""}`} />
              </button>
            </div>
            <div className="text-[11px] text-ink-3 font-mono tabular-nums truncate">
              {health && !offline
                ? `${health.n_creators.toLocaleString()} creators · ${
                    health.llm.configured ? health.llm.model : "Rule + LLM"
                  }`
                : "FastAPI · port 8000"}
            </div>
          </div>
        </div>
      </nav>

      {/* What's new card */}
      <div className="px-3 pb-3">
        <div className="rounded-xl border border-line bg-surface p-3.5">
          <div className="text-xs font-medium text-ink mb-2.5">What&apos;s new</div>
          <ul className="space-y-2">
            {CHANGELOG.map((item) => (
              <li key={item.label}>
                <Link
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className="flex items-center gap-2 text-xs text-ink-2 hover:text-ink transition-colors"
                >
                  <span className="w-1 h-1 rounded-full bg-ink-3 shrink-0" aria-hidden="true" />
                  <span className="truncate">{item.label}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Footer chip */}
      <div className="px-3 pb-4">
        <Link
          href="/analytics"
          onClick={() => setMobileOpen(false)}
          className="flex items-center gap-2.5 px-2 py-2 rounded-xl border border-line bg-surface hover:border-line-strong transition-colors"
        >
          <span className="w-7 h-7 rounded-lg bg-surface-2 border border-line flex items-center justify-center text-ink-2 shrink-0">
            <BookOpen className="w-3.5 h-3.5" strokeWidth={1.75} />
          </span>
          <span className="min-w-0">
            <span className="block text-xs font-medium text-ink truncate">Methodology</span>
            <span className="block text-[11px] text-ink-3 truncate">Backtests &amp; metrics</span>
          </span>
        </Link>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-paper text-ink flex">
      <aside className="hidden lg:block fixed inset-y-0 left-0 z-30">{SidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10">{SidebarContent}</div>
        </div>
      )}

      <div className="flex-1 lg:pl-[248px] flex flex-col min-w-0">
        {/* Page header */}
        <header className="sticky top-0 z-20 bg-paper/85 backdrop-blur-md border-b border-line">
          <div className="max-w-[1240px] mx-auto px-5 sm:px-8 py-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                onClick={() => setMobileOpen(true)}
                className="lg:hidden p-2 rounded-lg border border-line bg-surface text-ink-2"
                aria-label="Open menu"
              >
                <Menu className="w-4 h-4" />
              </button>
              <div className="min-w-0">
                <h1 className="text-[18px] sm:text-[20px] font-semibold leading-none tracking-[-0.01em] text-ink">
                  {title}
                </h1>
                {subtitle && (
                  <p className="text-xs text-ink-3 mt-1.5 truncate max-w-xl">{subtitle}</p>
                )}
              </div>
            </div>

            {health && !offline && (
              <div className="flex items-center gap-2">
                <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-line bg-surface text-[11px] text-ink-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-ok" aria-hidden="true" />
                  {health.is_mock_data ? "Mock data" : "Live data"} ·{" "}
                  {health.n_creators.toLocaleString()} creators
                </span>
                <span className="hidden sm:inline-flex px-3 py-1.5 rounded-full border border-line bg-surface text-[11px] text-ink-3">
                  {health.llm.configured ? health.llm.model : "Rule + guardrail"}
                </span>
              </div>
            )}
          </div>
        </header>

        {offline && (
          <div className="max-w-[1240px] w-full mx-auto px-5 sm:px-8 pt-5">
            <div
              role="alert"
              className="rounded-xl border border-bad/25 bg-bad/5 px-4 py-3 text-xs text-ink flex flex-wrap items-center justify-between gap-3"
            >
              <span>
                Backend offline. Start FastAPI on port 8000:{" "}
                <span className="font-mono text-ink-2">uvicorn backend.main:app --reload --port 8000</span>
              </span>
              <button
                onClick={checkBackend}
                className="px-3 py-1 rounded-full bg-ink text-paper text-[11px] font-medium hover:bg-accent transition-colors"
              >
                Retry
              </button>
            </div>
          </div>
        )}

        <main className="page-enter flex-1 max-w-[1240px] w-full mx-auto px-5 sm:px-8 py-7">
          {children}
        </main>
      </div>

      {cmdOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-28 px-4">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setCmdOpen(false)}
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Search"
            className="relative z-10 w-full max-w-md rounded-2xl bg-surface border border-line-strong overflow-hidden shadow-[0_24px_60px_rgba(0,0,0,0.55)]"
          >
            <div className="flex items-center gap-2.5 px-4 py-3 border-b border-line">
              <Search className="w-4 h-4 text-ink-3" />
              <input
                autoFocus
                value={cmdQuery}
                onChange={(e) => setCmdQuery(e.target.value)}
                placeholder="Jump to page…"
                className="w-full bg-transparent text-sm text-ink placeholder:text-ink-3 focus:outline-none"
              />
            </div>
            <div className="p-2">
              {filteredNav.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.href}
                    onClick={() => {
                      router.push(item.href);
                      setCmdOpen(false);
                    }}
                    className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-[13px] text-ink-2 hover:text-ink hover:bg-surface-2 text-left transition-colors"
                  >
                    <Icon className="w-4 h-4 text-ink-3" strokeWidth={1.75} />
                    <span>{item.label}</span>
                  </button>
                );
              })}
              {filteredNav.length === 0 && (
                <div className="px-3 py-6 text-center text-xs text-ink-3">
                  No page matches “{cmdQuery}”.
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
