"use client";

import React, { useMemo, useState } from "react";
import { ArrowUpDown, ChevronDown, ChevronUp, Search } from "lucide-react";
import { SectionCard } from "@/components/common/UiPrimitives";
import { formatCompact, formatINR, formatNumber, riskMeta, shortCreatorId } from "@/lib/format";
import type { PlanCreator } from "@/types/campaign";

type SortKey = "amount" | "expected" | "posts" | "audit_risk" | "followers";

export function CreatorAllocationTable({ creators }: { creators: PlanCreator[] }) {
  const [query, setQuery] = useState("");
  const [riskFilter, setRiskFilter] = useState<"all" | "healthy" | "caution" | "high">("all");
  const [sortKey, setSortKey] = useState<SortKey>("amount");
  const [sortAsc, setSortAsc] = useState(false);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return creators
      .filter((c) => {
        const label = (c.display_name || c.creator_id).toLowerCase();
        const niche = (c.niche || "").toLowerCase();
        if (q && !label.includes(q) && !niche.includes(q) && !c.creator_id.toLowerCase().includes(q) && !c.reason.toLowerCase().includes(q)) {
          return false;
        }
        const r = c.audit_risk ?? 0;
        if (riskFilter === "healthy" && r >= 0.35) return false;
        if (riskFilter === "caution" && (r < 0.35 || r >= 0.65)) return false;
        if (riskFilter === "high" && r < 0.65) return false;
        return true;
      })
      .sort((a, b) => {
        const av = a[sortKey] ?? 0;
        const bv = b[sortKey] ?? 0;
        return sortAsc ? Number(av) - Number(bv) : Number(bv) - Number(av);
      });
  }, [creators, query, riskFilter, sortKey, sortAsc]);

  function toggleSort(key: SortKey) {
    if (sortKey === key) setSortAsc(!sortAsc);
    else {
      setSortKey(key);
      setSortAsc(false);
    }
  }

  return (
    <SectionCard
      id="results"
      title="Optimized creator allocation"
      subtitle="Every backed creator, post count, 80% prediction range, 28-day publish chance, and audit risk."
      action={
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-ink-3 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search creator or reason…"
              aria-label="Search creators"
              className="pl-8 pr-3.5 py-1.5 rounded-full bg-paper border border-line text-xs text-ink placeholder:text-ink-3 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
            />
          </div>
          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value as typeof riskFilter)}
            aria-label="Filter by risk"
            className="px-3 py-1.5 rounded-full bg-paper border border-line text-xs text-ink-2 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15"
          >
            <option value="all">All risk levels</option>
            <option value="healthy">Healthy (&lt; 0.35)</option>
            <option value="caution">Caution (0.35–0.65)</option>
            <option value="high">High risk (&ge; 0.65)</option>
          </select>
        </div>
      }
    >
      <div className="overflow-x-auto -mx-5 sm:-mx-7 px-5 sm:px-7">
        <table className="w-full text-left border-collapse min-w-[920px]">
          <thead>
            <tr className="border-b border-line text-[11px] font-medium text-ink-3">
              <th className="py-3 pr-3 font-medium">Creator</th>
              <th className="py-3 px-3 font-medium">
                <button onClick={() => toggleSort("followers")} className="inline-flex items-center gap-1 hover:text-ink transition-colors">
                  Followers <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3 font-medium">
                <button onClick={() => toggleSort("posts")} className="inline-flex items-center gap-1 hover:text-ink transition-colors">
                  Posts <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3 font-medium">
                <button onClick={() => toggleSort("amount")} className="inline-flex items-center gap-1 hover:text-ink transition-colors">
                  Total cost <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3 font-medium">
                <button onClick={() => toggleSort("expected")} className="inline-flex items-center gap-1 hover:text-ink transition-colors">
                  Expected <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3 font-medium">80% range / post</th>
              <th className="py-3 px-3 font-medium">28d publish chance</th>
              <th className="py-3 px-3 font-medium">
                <button onClick={() => toggleSort("audit_risk")} className="inline-flex items-center gap-1 hover:text-ink transition-colors">
                  Audit risk <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 pl-3 text-right font-medium">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line text-xs">
            {filtered.map((c) => {
              const rm = riskMeta(c.audit_risk);
              const isOpen = !!expanded[c.creator_id];
              return (
                <React.Fragment key={c.creator_id}>
                  <tr className="hover:bg-paper/70 transition-colors">
                    <td className="py-3.5 pr-3">
                      <div className="flex items-center gap-3">
                        <div className="w-8 h-8 rounded-full bg-paper border border-line flex items-center justify-center font-mono text-[10px] text-ink-2 uppercase shrink-0">
                          {(c.display_name || c.niche || c.creator_id).slice(0, 2)}
                        </div>
                        <div className="min-w-0">
                          <div className="font-medium text-ink truncate max-w-[200px]">
                            {c.display_name || shortCreatorId(c.creator_id)}
                          </div>
                          <div className="text-[11px] text-ink-3 tabular-nums">
                            {c.niche || "Creator"} · {formatINR(c.price_per_post)}/post
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="py-3.5 px-3 tabular-nums text-ink-2">{formatCompact(c.followers)}</td>
                    <td className="py-3.5 px-3 tabular-nums font-medium text-ink">{c.posts}</td>
                    <td className="py-3.5 px-3 tabular-nums font-medium text-ink">{formatINR(c.amount)}</td>
                    <td className="py-3.5 px-3 tabular-nums font-medium text-accent">{formatNumber(c.expected)}</td>
                    <td className="py-3.5 px-3 tabular-nums text-ink-2">
                      {formatNumber(c.low)} – {formatNumber(c.high)}
                    </td>
                    <td className="py-3.5 px-3">
                      <div className="flex flex-wrap gap-1">
                        {c.publish_chance.map((p, idx) => (
                          <span
                            key={idx}
                            className="px-1.5 py-0.5 rounded-md bg-paper border border-line text-ink-2 font-mono text-[11px] tabular-nums"
                          >
                            {Math.round(p * 100)}%
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3.5 px-3">
                      <span className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-medium ${rm.classes}`}>
                        {rm.label}
                      </span>
                    </td>
                    <td className="py-3.5 pl-3 text-right">
                      <button
                        type="button"
                        onClick={() => setExpanded((prev) => ({ ...prev, [c.creator_id]: !prev[c.creator_id] }))}
                        aria-expanded={isOpen}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-accent hover:underline"
                      >
                        {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                        Why
                      </button>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr className="bg-paper/60">
                      <td colSpan={9} className="px-4 py-4 text-xs text-ink-2 space-y-1.5">
                        <div className="leading-relaxed">
                          <span className="text-ink font-medium">Selection rationale: </span>
                          {c.reason}
                        </div>
                        {c.reasons?.length > 0 && (
                          <div className="text-[11px] text-ink-3 leading-relaxed">
                            Audit signals: {c.reasons.join(" · ")}
                          </div>
                        )}
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {filtered.length === 0 && (
        <div className="py-10 text-center text-xs text-ink-3">
          No creators match the current search or risk filter.
        </div>
      )}
    </SectionCard>
  );
}
