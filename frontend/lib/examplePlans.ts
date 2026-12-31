import raw from "@/lib/data/example-plans.json";
import type { MoneySegment } from "@/lib/money";

/** Static example plans, built by make_example_plans.py with the real planner (save=False). */
export interface ExampleCreator {
  key: string;
  label: string;
  followers: number;
  price_per_post: number;
  posts: number;
  amount: number;
  low: number;
  mid: number;
  high: number;
  expected: number;
  audit_risk: number | null;
}

export interface ExamplePlan {
  budget: number;
  spent: number;
  remaining: number;
  total: { low: number; mid: number; high: number };
  creators: ExampleCreator[];
  rejected_count: number;
  runtime_seconds: number;
}

export interface DatasetFacts {
  creators: number;
  posts: number;
  topics: number;
  unseen_creators: number;
  collected: string;
  test_start: string;
}

export const DATASET = raw.dataset as DatasetFacts;
export const EXAMPLE_PLANS = raw.plans as ExamplePlan[];
export const DEFAULT_PLAN_INDEX = Math.max(
  0,
  EXAMPLE_PLANS.findIndex((p) => p.budget === 1_000_000)
);

export function planToSegments(plan: ExamplePlan): MoneySegment[] {
  return plan.creators.map((c) => ({
    key: c.key,
    label: c.label,
    amount: c.amount,
    posts: c.posts,
    // Per-post range times posts, so the bar matches the plan's total "Likely views".
    low: c.low * c.posts,
    high: c.high * c.posts,
    risk: c.audit_risk,
  }));
}

export function planPosts(plan: ExamplePlan): number {
  return plan.creators.reduce((sum, c) => sum + c.posts, 0);
}
