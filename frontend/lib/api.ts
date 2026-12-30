import type {
  BriefData,
  GeneratePlanResponse,
  HealthResponse,
  Limits,
  LlmTelemetry,
  PlanResponse,
  ScoreboardsResponse,
  StressTestResponse,
  Toggles,
  TrendTopic,
} from "@/types/campaign";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000";

const DEFAULT_TIMEOUT_MS = 30_000;

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = DEFAULT_TIMEOUT_MS
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(init.headers || {}),
      },
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(errBody.detail || `Request failed (${res.status})`);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new Error("Request timed out while waiting for backend.");
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export const fetchHealth = () => requestJson<HealthResponse>("/api/health", {}, 8_000);

export const fetchDefaultBrief = () =>
  requestJson<{ brief: BriefData; topics: string[]; trend_topics: TrendTopic[] }>(
    "/api/brief/default",
    {},
    10_000
  );

export const parseBrief = (text: string, default_budget: number) =>
  requestJson<{ brief: BriefData; telemetry: LlmTelemetry }>("/api/brief/parse", {
    method: "POST",
    body: JSON.stringify({ text, default_budget }),
  });

export const generatePlan = (payload: {
  budget: number;
  brief?: BriefData;
  toggles: Toggles;
  limits: Limits;
}) =>
  requestJson<GeneratePlanResponse>(
    "/api/plan/generate",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    60_000
  );

export const runStressTest = (payload: {
  budget: number;
  brief?: BriefData;
  toggles: Toggles;
  limits: Limits;
  fault_creator_id: string;
  fault_type: string;
}) =>
  requestJson<StressTestResponse>(
    "/api/plan/stress-test",
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    60_000
  );

export const askCopilot = (payload: {
  question: string;
  plan: PlanResponse;
  toggles: Toggles;
  limits: Limits;
}) =>
  requestJson<{
    answer: string;
    suggested_budget?: number;
    preview_plan?: PlanResponse;
    telemetry: LlmTelemetry;
  }>("/api/plan/ask", {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const approvePlan = (plan: PlanResponse) =>
  requestJson<{ approved: boolean; plan: PlanResponse }>("/api/plan/approve", {
    method: "POST",
    body: JSON.stringify({ plan }),
  });

export const fetchScoreboards = () =>
  requestJson<ScoreboardsResponse>("/api/analytics/scoreboards", {}, 120_000);
