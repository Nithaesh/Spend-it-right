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
    <div className="rounded-3xl bg-[#14101A] border border-white/[0.08] p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h3 className="text-base font-semibold text-[#F5F2FA]">
            Expected Performance Across Selected Creators
          </h3>
          <p className="text-xs text-[#9E97AC]">
            Hover any point to inspect the 80% prediction interval (low–high) and INR allocation.
          </p>
        </div>
        <div className="px-3 py-1 rounded-full bg-[#1E1828] border border-white/[0.08] text-xs font-mono text-[#D6BAFF] tabular-nums">
          80% Total: {formatNumber(plan.total.low)} – {formatNumber(plan.total.high)}
        </div>
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 12, right: 16, left: 0, bottom: 8 }}>
            <defs>
              <linearGradient id="heliosPlum" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#D6BAFF" stopOpacity={0.35} />
                <stop offset="95%" stopColor="#D6BAFF" stopOpacity={0.0} />
              </linearGradient>
            </defs>
            <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
            <XAxis
              dataKey="name"
              tick={{ fill: "#9E97AC", fontSize: 11 }}
              axisLine={{ stroke: "rgba(255,255,255,0.08)" }}
              tickLine={false}
            />
            <YAxis
              tick={{ fill: "#9E97AC", fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 1000)}k` : String(v))}
            />
            <Tooltip
              contentStyle={{
                backgroundColor: "#1D1726",
                border: "1px solid rgba(214,186,255,0.25)",
                borderRadius: "14px",
                fontSize: "12px",
                color: "#F5F2FA",
              }}
              formatter={(value: unknown, _name: unknown, props: { payload?: { low?: number; high?: number; cost?: number; posts?: number } }) => {
                const p = props?.payload;
                return [
                  `${formatNumber(Number(value))} (80% range: ${formatNumber(p?.low)}–${formatNumber(p?.high)} · ${formatINR(p?.cost)} for ${p?.posts}p)`,
                  "Mid / Post",
                ];
              }}
            />
            <Area
              type="monotone"
              dataKey="mid"
              stroke="#D6BAFF"
              strokeWidth={2.5}
              fillOpacity={1}
              fill="url(#heliosPlum)"
              activeDot={{ r: 6, fill: "#F5F2FA", stroke: "#D6BAFF", strokeWidth: 2 }}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
