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
      title="Optimized Creator Allocation"
      subtitle="Every backed creator, post count, 80% prediction interval, 28-day publish probability, and audit risk."
      action={
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-[#737585] absolute left-2.5 top-2.5" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search creator or reason…"
              className="pl-8 pr-3 py-1.5 rounded-lg bg-[#101116] border border-white/[0.08] text-xs text-[#F3F3F7] placeholder:text-[#737585] focus:outline-none focus:border-[#9885FF]"
            />
          </div>
          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value as typeof riskFilter)}
            aria-label="Filter by risk"
            className="px-2.5 py-1.5 rounded-lg bg-[#101116] border border-white/[0.08] text-xs text-[#A1A2B0] focus:outline-none focus:border-[#9885FF]"
          >
            <option value="all">All risk levels</option>
            <option value="healthy">Healthy (&lt; 0.35)</option>
            <option value="caution">Caution (0.35–0.65)</option>
            <option value="high">High Risk (&ge; 0.65)</option>
          </select>
        </div>
      }
    >
      <div className="overflow-x-auto -mx-5 sm:-mx-6 px-5 sm:px-6">
        <table className="w-full text-left border-collapse min-w-[860px]">
          <thead>
            <tr className="border-b border-white/[0.08] text-[11px] font-medium text-[#737585]">
              <th className="py-3 pr-3">Creator</th>
              <th className="py-3 px-3">
                <button onClick={() => toggleSort("followers")} className="inline-flex items-center gap-1 hover:text-[#F3F3F7]">
                  Followers <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3">
                <button onClick={() => toggleSort("posts")} className="inline-flex items-center gap-1 hover:text-[#F3F3F7]">
                  Posts <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3">
                <button onClick={() => toggleSort("amount")} className="inline-flex items-center gap-1 hover:text-[#F3F3F7]">
                  Total Cost <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3">
                <button onClick={() => toggleSort("expected")} className="inline-flex items-center gap-1 hover:text-[#F3F3F7]">
                  Expected <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 px-3">80% Range / Post</th>
              <th className="py-3 px-3">28d Publish Chance</th>
              <th className="py-3 px-3">
                <button onClick={() => toggleSort("audit_risk")} className="inline-flex items-center gap-1 hover:text-[#F3F3F7]">
                  Audit Risk <ArrowUpDown className="w-3 h-3" />
                </button>
              </th>
              <th className="py-3 pl-3 text-right">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[0.06] text-xs">
            {filtered.map((c) => {
              const rm = riskMeta(c.audit_risk);
              const isOpen = !!expanded[c.creator_id];
              return (
                <React.Fragment key={c.creator_id}>
                  <tr className="hover:bg-[#20212B]/60 transition">
                    <td className="py-3 pr-3">
                      <div className="flex items-center gap-2.5">
                        <div className="w-8 h-8 rounded-full bg-gradient-to-br from-[#5D497A]/50 to-[#252631] border border-white/[0.10] flex items-center justify-center font-mono text-[10px] text-[#D6BAFF] uppercase">
                          {(c.niche || c.creator_id).slice(0, 2)}
                        </div>
                        <div>
                          <div className="font-medium text-[#F5F2FA]">
                            {c.display_name || shortCreatorId(c.creator_id)}
                          </div>
                          <div className="text-[11px] text-[#9E97AC] tabular-nums">
                            {c.niche || "Creator"} · {formatINR(c.price_per_post)}/post
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-3 tabular-nums text-[#A1A2B0]">{formatCompact(c.followers)}</td>
                    <td className="py-3 px-3 tabular-nums font-medium text-[#F3F3F7]">{c.posts}</td>
                    <td className="py-3 px-3 tabular-nums font-semibold text-[#F3F3F7]">{formatINR(c.amount)}</td>
                    <td className="py-3 px-3 tabular-nums font-medium text-[#829EFF]">{formatNumber(c.expected)}</td>
                    <td className="py-3 px-3 tabular-nums text-[#A1A2B0]">
                      {formatNumber(c.low)} – {formatNumber(c.high)}
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex flex-wrap gap-1">
                        {c.publish_chance.map((p, idx) => (
                          <span
                            key={idx}
                            className="px-1.5 py-0.5 rounded bg-[#252631] text-[#F3F3F7] font-mono text-[11px] tabular-nums"
                          >
                            {Math.round(p * 100)}%
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-3">
                      <span className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-medium ${rm.classes}`}>
                        {rm.label}
                      </span>
                    </td>
                    <td className="py-3 pl-3 text-right">
                      <button
                        type="button"
                        onClick={() => setExpanded((prev) => ({ ...prev, [c.creator_id]: !prev[c.creator_id] }))}
                        className="inline-flex items-center gap-1 text-[11px] text-[#9885FF] hover:text-[#B99AFB]"
                      >
                        {isOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                        Why
                      </button>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr className="bg-[#101116]/60">
                      <td colSpan={9} className="px-4 py-3 text-xs text-[#A1A2B0] space-y-1.5">
                        <div>
                          <span className="text-[#F3F3F7] font-medium">Selection rationale: </span>
                          {c.reason}
                        </div>
                        {c.reasons?.length > 0 && (
                          <div className="text-[11px] text-[#737585]">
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
        <div className="py-8 text-center text-xs text-[#737585]">
          No creators match the current search or risk filter.
        </div>
      )}
    </SectionCard>
  );
}
