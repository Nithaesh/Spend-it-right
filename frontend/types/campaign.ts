export interface HealthResponse {
  status: string;
  is_mock_data: boolean;
  n_creators: number;
  n_posts: number;
  n_topics: number;
  as_of: string;
  llm: {
    configured: boolean;
    model: string;
    base_url?: string;
  };
}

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

export interface TrendTopic {
  topic: string;
  past_posts: number;
  predicted_posts: number;
  growth: number;
  rank: number;
}

export interface PlanCreator {
  creator_id: string;
  creator_name?: string;
  display_name?: string;
  niche?: string;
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

export interface RejectedCreator {
  creator_id: string;
  creator_name?: string;
  display_name?: string;
  niche?: string;
  followers: number;
  why: string;
  code: string;
  fit: number;
  low: number;
  high: number;
  price_per_post: number;
}

export interface DisagreementItem {
  type: string;
  creators: string[];
  creator_labels?: string[];
  detail: string;
  settled: string;
}

export interface FlipPoint {
  creator_id: string;
  creator_name?: string;
  display_name?: string;
  posts: number;
  flip_drop_pct: number | null;
  note: string;
}

export interface WhatWouldChangeItem {
  trigger: string;
  effect: string;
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
  rejected: RejectedCreator[];
  disagreements: DisagreementItem[];
  risk_notes: string[];
  what_would_change_it: WhatWouldChangeItem[];
  flip_points: FlipPoint[];
  runtime_seconds?: number;
  approved: boolean;
}

export interface DecisionRecord {
  creator_id: string;
  action: string;
  reason: string;
  by: string;
}

export interface LedgerSummary {
  as_of: string;
  decisions_applied: number;
  actual_with_decisions: number;
  actual_ignoring_decisions: number;
  net_gain: number;
}

export interface LlmTelemetry {
  mode: string;
  model?: string;
  tokens_in?: number;
  tokens_out?: number;
  cost_usd?: number;
  latency_ms?: number;
  cached?: boolean;
  guardrail_rejections?: number;
  error?: string;
}

export interface GeneratePlanResponse {
  plan: PlanResponse;
  decisions: DecisionRecord[];
  ledger: LedgerSummary;
  llm_telemetry: LlmTelemetry;
}

export interface StressTestResponse {
  before: PlanResponse;
  after: PlanResponse;
  changes: Array<{ creator_id: string; display_name?: string; before_posts: number; after_posts: number }>;
  fault_applied: Record<string, { risk: number; reason: string }>;
}

export interface ScoreboardsResponse {
  trend_5date: Array<{
    date: string;
    eligible: number;
    top_k: number;
    model_hits: number;
    baseline_hits: number;
    random_expected: number;
  }>;
  planner_5date: Array<{
    date: string;
    full: number;
    most_followed: number;
    planner_baseline: number;
    no_trend: number;
    no_audit: number;
    no_intel: number;
  }>;
  auditor_removal_20pct: {
    n_altered: number;
    with_auditor: number;
    without_auditor: number;
    saved_results: number;
  };
  ml_final_test: Array<{
    label: string;
    n_posts: number;
    mae: number;
    median_ae?: number;
    coverage: number;
    mean_width: number;
    n_creators?: number;
  }>;
  ml_bootstrap: {
    n_creators?: number;
    n_posts?: number;
    mean_mae_improvement: number;
    ci_95_low: number;
    ci_95_high: number;
    clear_win: boolean;
  };
  audit_20_draws: Array<{
    gap_mode: string;
    replace_mode: string;
    auditor_avg: { total: number; spike: number; gap: number; replacement: number };
    jump_baseline_avg: { total: number; spike: number; gap: number; replacement: number };
    improvement: number;
  }>;
}
