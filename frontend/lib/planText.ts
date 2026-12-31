import type { DisagreementItem, PlanCreator, RejectedCreator } from "@/types/campaign";

/** Pull the plain-language facts out of the planner's longer reason string. */
export function explainPicked(c: PlanCreator): {
  rank: { pos: number; of: number } | null;
  fit: number | null;
  capNote: string | null;
} {
  const text = c.reason ?? "";
  const rank = /ranks (\d+) of (\d+) eligible/.exec(text);
  const fit = /brief fit ([\d.]+)/.exec(text);
  const cap = /(another post would break the [\d.]+% cap)/.exec(text);
  return {
    rank: rank ? { pos: Number(rank[1]), of: Number(rank[2]) } : null,
    fit: fit ? Number(fit[1]) : null,
    capNote: cap ? cap[1] : null,
  };
}

export function topicLabel(topic: string): string {
  return topic.replace(/_/g, " ");
}

export function sentenceCase(text: string): string {
  if (!text) return text;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function rejectedWhy(r: RejectedCreator): string {
  return sentenceCase(r.why || "Not chosen for this budget.");
}

export function disagreementTitle(d: DisagreementItem): string {
  const names = (d.creator_labels?.length ? d.creator_labels : d.creators) || [];
  const who = names.slice(0, 3).join(", ") || "A creator";
  return names.length > 3 ? `${who} and ${names.length - 3} more` : who;
}

const AGENT_NAMES: Record<string, string> = {
  trend: "Trend Scout",
  intel: "Influencer Intel",
  audit: "Campaign Auditor",
  planner: "Budget Planner",
};

export function disagreementAgents(type: string): string {
  return type
    .split("_vs_")
    .map((part) => AGENT_NAMES[part] ?? sentenceCase(part.replace(/_/g, " ")))
    .join(" vs ");
}
