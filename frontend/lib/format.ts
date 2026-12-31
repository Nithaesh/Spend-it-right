export function formatINR(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return "₹" + Math.round(value).toLocaleString("en-IN");
}

/** Short Indian money label: ₹50K, ₹2.5L, ₹1.2Cr. Used for tight spaces only. */
export function formatINRShort(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= 10_000_000) {
    const v = abs / 10_000_000;
    return `${sign}₹${v >= 10 || Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1)}Cr`;
  }
  if (abs >= 100_000) {
    const v = abs / 100_000;
    return `${sign}₹${Number.isInteger(v) ? v.toFixed(0) : v.toFixed(1)}L`;
  }
  if (abs >= 1_000) {
    const v = abs / 1_000;
    return `${sign}₹${Number.isInteger(v) ? v.toFixed(0) : v.toFixed(0)}K`;
  }
  return `${sign}₹${Math.round(abs)}`;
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

export function formatDateShort(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function formatSigned(value: number, digits = 0): string {
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${sign}${Math.abs(value).toLocaleString("en-IN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

export type RiskTone = "neutral" | "ok" | "risk" | "excluded";

export function riskBand(risk: number | null | undefined): {
  label: string;
  level: "low" | "medium" | "high" | "off" | "none";
  tone: RiskTone;
  value: string;
} {
  if (risk === null || risk === undefined) {
    return { label: "Audit off", level: "off", tone: "neutral", value: "—" };
  }
  const value = risk.toFixed(2);
  if (risk >= 0.65) return { label: "High risk", level: "high", tone: "excluded", value };
  if (risk >= 0.35) return { label: "Check first", level: "medium", tone: "risk", value };
  return { label: "Looks clean", level: "low", tone: "ok", value };
}

/** Older helper kept for pages that are not redesigned yet. */
export function riskMeta(risk: number | null | undefined): {
  label: string;
  tone: "success" | "warning" | "danger" | "neutral";
  classes: string;
} {
  if (risk === null || risk === undefined) {
    return { label: "Audit off", tone: "neutral", classes: "bg-surface-2 text-ink-3 border border-line" };
  }
  if (risk >= 0.65) {
    return { label: `High Risk (${risk.toFixed(2)})`, tone: "danger", classes: "bg-bad/10 text-bad border border-bad/25" };
  }
  if (risk >= 0.35) {
    return { label: `Caution (${risk.toFixed(2)})`, tone: "warning", classes: "bg-warn/10 text-warn border border-warn/25" };
  }
  return { label: `Healthy (${risk.toFixed(2)})`, tone: "success", classes: "bg-ok/10 text-ok border border-ok/25" };
}
