"use client";

import React from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatINR, formatNumber } from "@/lib/format";
import type { PlanCreator, PlanResponse } from "@/types/campaign";

export function PlanCharts({ plan }: { plan: PlanResponse }) {
  const chartData = plan.creators.map((c: PlanCreator, idx: number) => ({
    name: c.display_name || `Creator #${idx + 1}`,
    niche: c.niche || "General",
    mid: c.mid,
    low: c.low,
    high: c.high,
    cost: c.amount,
    posts: c.posts,
  }));

  return (
    <div className="rounded-[18px] bg-surface border border-line p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-6">
        <div>
          <div className="flex items-center gap-2 text-xs text-ink-2">
            Expected results over creator picks
          </div>
          <div className="mt-2 flex flex-wrap items-baseline gap-2.5">
            <span className="text-[32px] font-semibold leading-none tracking-[-0.02em] tabular-nums text-ink">
              {formatNumber(plan.total.mid)}
            </span>
            <span className="text-xs text-ink-3">estimated mid reach</span>
          </div>
          <p className="text-[11px] text-ink-3 mt-2">
            Hover any point to see the 80% prediction range and the INR allocation.
          </p>
        </div>
        <div className="px-3 py-1.5 rounded-full bg-surface-2 text-[11px] font-mono text-ink-2 tabular-nums">
          80% total: {formatNumber(plan.total.low)} – {formatNumber(plan.total.high)}
        </div>
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 12, right: 16, left: 0, bottom: 8 }}>
            <defs>
              <linearGradient id="ledgerBlue" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#E6E7E9" stopOpacity={0.22} />
                <stop offset="95%" stopColor="#E6E7E9" stopOpacity={0.0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
            <XAxis
              dataKey="name"
              tick={{ fill: "#6E7378", fontSize: 11, fontFamily: "var(--font-mono)" }}
              tickFormatter={(v: string) => (v.length > 14 ? `${v.slice(0, 13)}…` : v)}
              axisLine={{ stroke: "rgba(255,255,255,0.10)" }}
              tickLine={false}
            />
            <YAxis
              tick={{ fill: "#6E7378", fontSize: 11, fontFamily: "var(--font-mono)" }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: "#1B1C1F",
                border: "1px solid rgba(255,255,255,0.12)",
                borderRadius: "12px",
                fontSize: "12px",
                color: "#F2F3F4",
                boxShadow: "0 12px 32px rgba(0,0,0,0.5)",
              }}
              labelStyle={{ color: "#F2F3F4", fontWeight: 500, marginBottom: "2px" }}
              formatter={(value: unknown, _name: unknown, props: { payload?: { low?: number; high?: number; cost?: number; posts?: number } }) => {
                const p = props?.payload;
                return [
                  `${formatNumber(Number(value))} (80% range: ${formatNumber(p?.low)}–${formatNumber(p?.high)} · ${formatINR(p?.cost)} for ${p?.posts}p)`,
                  "Mid per post",
                ];
              }}
            />
            <Area
              type="monotone"
              dataKey="mid"
              stroke="#E8E9EA"
              strokeWidth={2}
              fillOpacity={1}
              fill="url(#ledgerBlue)"
              isAnimationActive={false}
              activeDot={{ r: 5, fill: "#0A0A0B", stroke: "#F2F3F4", strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
