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

/** The caller cancelled the request on purpose (for example, a newer keystroke). */
export class RequestCancelledError extends Error {
  constructor() {
    super("Request cancelled.");
    this.name = "RequestCancelledError";
  }
}

/** The backend could not be reached, answered with an error, or took too long. */
export class ApiError extends Error {
  status?: number;
  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

type JsonInit = RequestInit & { timeoutMs?: number };

async function requestJson<T>(path: string, init: JsonInit = {}): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, signal: outerSignal, ...rest } = init;
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onOuterAbort = () => controller.abort();
  if (outerSignal) {
    if (outerSignal.aborted) {
      clearTimeout(timer);
      throw new RequestCancelledError();
    }
    outerSignal.addEventListener("abort", onOuterAbort, { once: true });
  }

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...rest,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(rest.headers || {}),
      },
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { detail?: string } | null;
      throw new ApiError(
        body?.detail || `The server answered with an error (${res.status}).`,
        res.status
      );
    }
    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (outerSignal?.aborted) throw new RequestCancelledError();
    if (timedOut) {
      throw new ApiError(
        "The backend took too long to answer. Check that it is running, then try again."
      );
    }
    if (err instanceof TypeError || (err instanceof DOMException && err.name === "AbortError")) {
      throw new ApiError(
        `Cannot reach the backend at ${API_BASE}. Start it with: uvicorn backend.main:app --reload --port 8000`
      );
    }
    throw err;
  } finally {
    clearTimeout(timer);
    outerSignal?.removeEventListener("abort", onOuterAbort);
  }
}

export const fetchHealth = (signal?: AbortSignal) =>
  requestJson<HealthResponse>("/api/health", { signal, timeoutMs: 8_000 });

export const fetchDefaultBrief = (signal?: AbortSignal) =>
  requestJson<{ brief: BriefData; topics: string[]; trend_topics: TrendTopic[] }>(
    "/api/brief/default",
    { signal, timeoutMs: 10_000 }
  );

export const parseBrief = (text: string, default_budget: number, signal?: AbortSignal) =>
  requestJson<{ brief: BriefData; telemetry: LlmTelemetry }>("/api/brief/parse", {
    method: "POST",
    body: JSON.stringify({ text, default_budget }),
    signal,
    timeoutMs: 45_000,
  });

export const generatePlan = (
  payload: {
    budget: number;
    brief?: BriefData;
    toggles: Toggles;
    limits: Limits;
  },
  signal?: AbortSignal
) =>
  requestJson<GeneratePlanResponse>(
    "/api/plan/generate",
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
      timeoutMs: 90_000,
    }
  );

export const runStressTest = (
  payload: {
    budget: number;
    brief?: BriefData;
    toggles: Toggles;
    limits: Limits;
    fault_creator_id: string;
    fault_type: string;
  },
  signal?: AbortSignal
) =>
  requestJson<StressTestResponse>(
    "/api/plan/stress-test",
    {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
      timeoutMs: 120_000,
    }
  );

export const askCopilot = (
  payload: {
    question: string;
    plan: PlanResponse;
    toggles: Toggles;
    limits: Limits;
    brief?: BriefData;
  },
  signal?: AbortSignal
) =>
  requestJson<{
    answer: string;
    suggested_budget?: number;
    preview_plan?: PlanResponse;
    telemetry: LlmTelemetry;
  }>("/api/plan/ask", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
    timeoutMs: 45_000,
  });

export const approvePlan = (plan: PlanResponse) =>
  requestJson<{ approved: boolean; plan: PlanResponse }>("/api/plan/approve", {
    method: "POST",
    body: JSON.stringify({ plan }),
    timeoutMs: 15_000,
  });

/** Walk-forward backtests. The first call is slow (over 45s); later calls use the backend cache. */
export const fetchScoreboards = (signal?: AbortSignal) =>
  requestJson<ScoreboardsResponse>("/api/analytics/scoreboards", {
    signal,
    timeoutMs: 240_000,
  });
