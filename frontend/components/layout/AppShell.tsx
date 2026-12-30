"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  Bot,
  Command,
  Compass,
  Menu,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import { fetchHealth } from "@/lib/api";
import type { HealthResponse } from "@/types/campaign";

const NAV_ITEMS = [
  { label: "Dashboard", href: "/", icon: Compass },
  { label: "Portfolio", href: "/#portfolio", icon: Bot },
  { label: "Analysis", href: "/analytics", icon: BarChart3 },
  { label: "Break It Live", href: "/stress-test", icon: ShieldAlert },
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

  const filteredNav = NAV_ITEMS.filter((item) =>
    item.label.toLowerCase().includes(cmdQuery.toLowerCase())
  );

  const SidebarContent = (
    <div className="flex flex-col h-full bg-[#0D0B11] border-r border-white/[0.06] w-[240px] select-none">
      {/* Brand */}
      <div className="px-6 py-6 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-2.5" onClick={() => setMobileOpen(false)}>
          <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-[#D6BAFF] to-[#8C70D8] flex items-center justify-center">
            <Sparkles className="w-3.5 h-3.5 text-[#0D0B11]" />
          </div>
          <span className="text-sm font-semibold tracking-tight text-[#F5F2FA]">Spend It Right</span>
        </Link>
        <button
          onClick={() => setMobileOpen(false)}
          className="lg:hidden p-1 text-[#9E97AC] hover:text-white"
          aria-label="Close navigation"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Pill Navigation (Helios Style) */}
      <nav className="flex-1 px-3 py-2 space-y-1.5" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = item.href === "/" ? pathname === "/" : pathname === item.href;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-3 px-4 py-2.5 rounded-full text-[13px] font-medium transition ${
                active
                  ? "bg-gradient-to-r from-[#5D497A]/70 via-[#382C4C]/50 to-transparent text-[#F5F2FA] border border-[#B99AFB]/25 shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]"
                  : "text-[#9E97AC] hover:text-[#F5F2FA] hover:bg-white/[0.03]"
              }`}
            >
              <Icon className={`w-4 h-4 ${active ? "text-[#D6BAFF]" : "text-[#7A7389]"}`} />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>

      {/* Bottom Status */}
      <div className="p-4 space-y-3 border-t border-white/[0.06]">
        <button
          onClick={() => setCmdOpen(true)}
          className="w-full flex items-center justify-between px-3 py-2 rounded-full bg-[#17131E] border border-white/[0.07] text-xs text-[#9E97AC] hover:text-white transition"
        >
          <span className="flex items-center gap-2">
            <Search className="w-3.5 h-3.5" /> Quick jump
          </span>
          <kbd className="text-[10px] font-mono text-[#7A7389] flex items-center gap-0.5">
            <Command className="w-2.5 h-2.5" />K
          </kbd>
        </button>

        <div className="rounded-2xl bg-[#14101A] border border-white/[0.06] p-3 space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <span className="flex items-center gap-1.5 font-medium">
              {offline ? (
                <>
                  <WifiOff className="w-3.5 h-3.5 text-[#F16F7E]" />
                  <span className="text-[#F16F7E]">Offline</span>
                </>
              ) : (
                <>
                  <Wifi className="w-3.5 h-3.5 text-[#4BCBA5]" />
                  <span className="text-[#F5F2FA]">Live API</span>
                </>
              )}
            </span>
            <button onClick={checkBackend} disabled={checking} className="text-[#7A7389] hover:text-white">
              <RefreshCw className={`w-3 h-3 ${checking ? "animate-spin" : ""}`} />
            </button>
          </div>
          {health && !offline && (
            <div className="text-[11px] text-[#7A7389] font-mono tabular-nums">
              {health.n_creators.toLocaleString()} creators · {health.llm.configured ? health.llm.model : "Rule + LLM"}
            </div>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[#0B090E] text-[#F5F2FA] flex">
      <aside className="hidden lg:block fixed inset-y-0 left-0 z-30">{SidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/75 backdrop-blur-xs" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10">{SidebarContent}</div>
        </div>
      )}

      <div className="flex-1 lg:pl-[240px] flex flex-col min-w-0">
        {/* Top Greeting Header */}
        <header className="sticky top-0 z-20 bg-[#0B090E]/85 backdrop-blur-md border-b border-white/[0.06]">
          <div className="max-w-[1380px] mx-auto px-4 sm:px-8 py-4 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <button
                onClick={() => setMobileOpen(true)}
                className="lg:hidden p-2 rounded-full bg-[#17131E] border border-white/[0.08] text-[#9E97AC]"
                aria-label="Open menu"
              >
                <Menu className="w-4 h-4" />
              </button>
              <div>
                <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-[#F5F2FA]">
                  {title}
                </h1>
                {subtitle && <p className="text-xs text-[#9E97AC] mt-0.5">{subtitle}</p>}
              </div>
            </div>

            {health && !offline && (
              <div className="flex items-center gap-2.5">
                <span className="px-3 py-1.5 rounded-full bg-[#17131E] border border-white/[0.08] text-xs text-[#D6BAFF] font-medium">
                  {health.is_mock_data ? "Mock Data" : "Real Data"} · {health.n_creators.toLocaleString()} Creators
                </span>
                <span className="hidden sm:inline-flex px-3 py-1.5 rounded-full bg-[#17131E] border border-white/[0.08] text-xs text-[#9E97AC]">
                  {health.llm.configured ? `LLM: ${health.llm.model}` : "LLM: Rule + Guardrail"}
                </span>
              </div>
            )}
          </div>
        </header>

        {offline && (
          <div className="max-w-[1380px] w-full mx-auto px-4 sm:px-8 pt-4">
            <div className="rounded-2xl bg-[#F16F7E]/10 border border-[#F16F7E]/30 px-4 py-3 text-xs text-[#F5F2FA] flex items-center justify-between">
              <span>Backend offline — start FastAPI on port 8000 (`uvicorn backend.main:app --reload --port 8000`).</span>
              <button onClick={checkBackend} className="px-3 py-1 rounded-full bg-[#252631] text-xs">
                Retry
              </button>
            </div>
          </div>
        )}

        <main className="flex-1 max-w-[1380px] w-full mx-auto px-4 sm:px-8 py-6">{children}</main>
      </div>

      {cmdOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-24 px-4">
          <div className="fixed inset-0 bg-black/75 backdrop-blur-xs" onClick={() => setCmdOpen(false)} />
          <div className="relative z-10 w-full max-w-md rounded-2xl bg-[#17131E] border border-white/[0.12] overflow-hidden shadow-2xl">
            <div className="flex items-center gap-2.5 px-4 py-3 border-b border-white/[0.08]">
              <Search className="w-4 h-4 text-[#7A7389]" />
              <input
                autoFocus
                value={cmdQuery}
                onChange={(e) => setCmdQuery(e.target.value)}
                placeholder="Jump to page…"
                className="w-full bg-transparent text-sm text-white focus:outline-none"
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
                    className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm text-[#9E97AC] hover:text-white hover:bg-white/[0.05] text-left"
                  >
                    <Icon className="w-4 h-4 text-[#D6BAFF]" />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
