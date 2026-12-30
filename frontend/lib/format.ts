export function formatINR(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return "₹" + Math.round(value).toLocaleString("en-IN");
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return Math.round(value).toLocaleString("en-IN");
}

export function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return String(Math.round(value));
}

export function shortCreatorId(id: string): string {
  if (!id) return "—";
  return id.length > 12 ? `${id.slice(0, 6)}…${id.slice(-4)}` : id;
}

export function riskMeta(risk: number | null | undefined): {
  label: string;
  tone: "success" | "warning" | "danger" | "neutral";
  classes: string;
} {
  if (risk === null || risk === undefined) {
    return {
      label: "Audit Off",
      tone: "neutral",
      classes: "bg-[#252631] text-[#A1A2B0] border border-white/10",
    };
  }
  if (risk >= 0.65) {
    return {
      label: `High Risk (${risk.toFixed(2)})`,
      tone: "danger",
      classes: "bg-[#F16F7E]/15 text-[#F16F7E] border border-[#F16F7E]/30",
    };
  }
  if (risk >= 0.35) {
    return {
      label: `Caution (${risk.toFixed(2)})`,
      tone: "warning",
      classes: "bg-[#F1B866]/15 text-[#F1B866] border border-[#F1B866]/30",
    };
  }
  return {
    label: `Healthy (${risk.toFixed(2)})`,
    tone: "success",
    classes: "bg-[#4BCBA5]/15 text-[#4BCBA5] border border-[#4BCBA5]/30",
  };
}
