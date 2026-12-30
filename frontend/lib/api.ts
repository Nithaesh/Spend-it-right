export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface Toggles {
  use_trend: boolean;
  use_audit: boolean;
  use_intel: boolean;
  use_live_llm: boolean;
}

export interface Limits {
  min_creators: number;
  max_mega: number;
  max_posts: number;
  max_share: number;
}

export interface BriefData {
  brand: string;
  goal: string;
  topics: string[];
  avoid: string[];
  budget: number;
}

export interface PlanCreator {
  creator_id: string;
  followers: number;
  price_per_post: number;
  posts: number;
  amount: number;
  low: number;
  mid: number;
  high: number;
  expected: number;
  publish_chance: number[];
  audit_risk: number | null;
  trend_factor: number;
  reason: string;
  reasons: string[];
}

export interface PlanResponse {
  as_of: string;
  budget: number;
  spent: number;
  remaining: number;
  toggles: Record<string, boolean>;
  creators: PlanCreator[];
  total: { low: number; mid: number; high: number };
  total_on_intel: { low: number; mid: number; high: number };
  rejected: Array<{ creator_id: string; followers: number; why: string; code: string; fit: number; low: number; high: number; price_per_post: number }>;
  disagreements: Array<{ type: string; creators: string[]; detail: string; settled: string }>;
  risk_notes: string[];
  what_would_change_it: Array<{ trigger: string; effect: string }>;
  flip_points: Array<{ creator_id: string; posts: number; flip_drop_pct: number | null; note: string }>;
  runtime_seconds?: number;
  approved: boolean;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Request failed");
  }
  return res.json();
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/api/health`);
  if (!res.ok) throw new Error("Backend unreachable");
  return res.json();
}

export async function fetchDefaultBrief() {
  const res = await fetch(`${API_BASE}/api/brief/default`);
  if (!res.ok) throw new Error("Failed to load brief");
  return res.json();
}

export const parseBrief = (text: string, default_budget: number) =>
  postJson<{ brief: BriefData; telemetry: Record<string, unknown> }>("/api/brief/parse", { text, default_budget });

export const generatePlan = (payload: { budget: number; brief?: BriefData; toggles: Toggles; limits: Limits }) =>
  postJson<{ plan: PlanResponse; decisions: Array<{ creator_id: string; action: string; reason: string; by: string }>; ledger: Record<string, unknown>; llm_telemetry: Record<string, unknown> }>("/api/plan/generate", payload);

export const runStressTest = (payload: { budget: number; brief?: BriefData; toggles: Toggles; limits: Limits; fault_creator_id: string; fault_type: string }) =>
  postJson<{ before: PlanResponse; after: PlanResponse; changes: Array<{ creator_id: string; before_posts: number; after_posts: number }> }>("/api/plan/stress-test", payload);

export const askCopilot = (payload: { question: string; plan: PlanResponse; toggles: Toggles; limits: Limits }) =>
  postJson<{ answer: string; suggested_budget?: number; telemetry: Record<string, unknown> }>("/api/plan/ask", payload);

export const approvePlan = (plan: PlanResponse) =>
  postJson<{ approved: boolean; plan: PlanResponse }>("/api/plan/approve", { plan });

export async function fetchScoreboards() {
  const res = await fetch(`${API_BASE}/api/analytics/scoreboards`);
  if (!res.ok) throw new Error("Failed to load scoreboards");
  return res.json();
}
