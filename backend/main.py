"""FastAPI backend exposing the Spend It Right 4-agent ML pipeline and live LLM services."""
from __future__ import annotations

import hashlib
import json
import sys
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import a_trend
import c_audit
import d_planner
from backend import llm_service
from common import TEST_START, creator_name, creator_names, load, read_json, write_json

app = FastAPI(title="Spend It Right API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TogglesModel(BaseModel):
    use_trend: bool = True
    use_audit: bool = True
    use_intel: bool = True
    use_live_llm: bool = True


class LimitsModel(BaseModel):
    min_creators: int = Field(default=d_planner.MIN_CREATORS, ge=1, le=20)
    max_mega: int = Field(default=d_planner.MAX_MEGA, ge=0, le=10)
    max_posts: int = Field(default=d_planner.MAX_POSTS, ge=1, le=5)
    max_share: float = Field(default=d_planner.MAX_SHARE, gt=0.05, le=1.0)


class BriefParseRequest(BaseModel):
    text: str
    default_budget: int = d_planner.DEFAULT_BUDGET


class PlanGenerateRequest(BaseModel):
    budget: int = d_planner.DEFAULT_BUDGET
    brief: dict[str, Any] | None = None
    toggles: TogglesModel = Field(default_factory=TogglesModel)
    limits: LimitsModel = Field(default_factory=LimitsModel)


class StressTestRequest(BaseModel):
    budget: int = d_planner.DEFAULT_BUDGET
    brief: dict[str, Any] | None = None
    toggles: TogglesModel = Field(default_factory=TogglesModel)
    limits: LimitsModel = Field(default_factory=LimitsModel)
    fault_creator_id: str
    fault_type: str = "spike"


class AskRequest(BaseModel):
    question: str
    plan: dict[str, Any]
    toggles: TogglesModel = Field(default_factory=TogglesModel)
    limits: LimitsModel = Field(default_factory=LimitsModel)
    brief: dict[str, Any] | None = None


class ApproveRequest(BaseModel):
    plan: dict[str, Any]


@app.get("/api/health")
def health() -> dict[str, Any]:
    creators, posts = load()
    topics = json.loads((ROOT / "data/topics.json").read_text(encoding="utf-8"))
    eval_cfg = ROOT / "AUDIT" / "evaluation_and_config.json"
    is_mock = True
    if eval_cfg.exists():
        is_mock = bool(json.loads(eval_cfg.read_text(encoding="utf-8")).get("is_mock_data", True))
    return {
        "status": "ok",
        "is_mock_data": is_mock,
        "n_creators": int(len(creators)),
        "n_posts": int(len(posts)),
        "n_topics": int(len(topics)),
        "as_of": str(TEST_START.date()),
        "llm": llm_service.llm_status(),
    }


@app.get("/api/brief/default")
def get_default_brief() -> dict[str, Any]:
    brief = json.loads((ROOT / "data/brief.json").read_text(encoding="utf-8"))
    topics = json.loads((ROOT / "data/topics.json").read_text(encoding="utf-8"))
    trend = read_json("trend.json")
    return {"brief": brief, "topics": list(topics.keys()), "trend_topics": trend.get("topics", [])}


@app.post("/api/brief/parse")
def parse_brief(req: BriefParseRequest) -> dict[str, Any]:
    parsed, telemetry = llm_service.parse_brief_with_llm(req.text, req.default_budget)
    return {"brief": parsed, "telemetry": telemetry}


def _creator_niche_labels() -> dict[str, str]:
    """Map each creator_id to their primary pre-test topic for human-readable UI labels."""
    _, posts = load()
    pre = posts[posts["published_at"] < TEST_START]
    if "topic" not in pre.columns or pre.empty:
        return {}
    top = pre.groupby("creator_id")["topic"].agg(lambda s: s.value_counts().index[0])
    return {str(cid): str(t).replace("_", " ").title() for cid, t in top.items()}


def _human_label(cid: str, niche_map: dict[str, str], rank_idx: int | None = None) -> str:
    """Real channel name when lookup.csv has it, otherwise a niche label."""
    cid = str(cid)
    name = creator_names().get(cid)
    if name:
        return name if rank_idx is None else f"{name} #{rank_idx}"
    niche = niche_map.get(cid, "Creator")
    tag = cid[:4].upper() if len(cid) > 8 else cid.upper()
    return f"{niche} · {tag}" if rank_idx is None else f"{niche} #{rank_idx}"


def _enrich_plan(plan: dict[str, Any]) -> dict[str, Any]:
    niche_map = _creator_niche_labels()
    names = creator_names()
    label_by_id: dict[str, str] = {}
    for idx, c in enumerate(plan.get("creators", []), start=1):
        cid = str(c["creator_id"])
        niche = niche_map.get(cid, "General")
        lbl = _human_label(cid, niche_map, rank_idx=idx)
        label_by_id[cid] = lbl
        c["display_name"] = lbl
        c["creator_name"] = names.get(cid, cid[:8].upper())
        c["niche"] = niche
    for r in plan.get("rejected", []):
        cid = str(r["creator_id"])
        niche = niche_map.get(cid, "General")
        lbl = _human_label(cid, niche_map)
        label_by_id[cid] = lbl
        r["display_name"] = lbl
        r["creator_name"] = names.get(cid, cid[:8].upper())
        r["niche"] = niche
    for f in plan.get("flip_points", []):
        cid = str(f["creator_id"])
        f["display_name"] = label_by_id.get(cid, _human_label(cid, niche_map))
    for d in plan.get("disagreements", []):
        d["creator_labels"] = [label_by_id.get(str(cid), _human_label(str(cid), niche_map)) for cid in d.get("creators", [])]
    return plan


@app.post("/api/plan/generate")
def generate_plan(req: PlanGenerateRequest) -> dict[str, Any]:
    try:
        plan = d_planner.run(
            TEST_START,
            budget=req.budget,
            use_trend=req.toggles.use_trend,
            use_audit=req.toggles.use_audit,
            use_intel=req.toggles.use_intel,
            save=True,
            brief_override=req.brief,
            limits=req.limits.model_dump(),
        )
    except SystemExit as err:
        raise HTTPException(status_code=400, detail=str(err))

    plan = _enrich_plan(plan)
    decisions = read_json("decisions.json").get("decisions", [])
    refined_decisions, llm_tel = llm_service.resolve_disagreements_with_llm(decisions, use_live_llm=req.toggles.use_live_llm)
    ledger = d_planner.disagreement_ledger(TEST_START, req.budget)
    return {"plan": plan, "decisions": refined_decisions, "ledger": ledger, "llm_telemetry": llm_tel}


@app.post("/api/plan/stress-test")
def stress_test(req: StressTestRequest) -> dict[str, Any]:
    fault_desc = {
        "spike": "Live planted spike fault (5x results in 14d window)",
        "gap": "Live planted gap fault (1/3 posting history deleted)",
        "replacement": "Live planted replacement fault (last 5 captions swapped)",
    }.get(req.fault_type, "Live planted fault by judge")
    extra_faults = {req.fault_creator_id: {"risk": 0.95, "reason": fault_desc}}
    try:
        before = d_planner.run(
            TEST_START,
            budget=req.budget,
            use_trend=req.toggles.use_trend,
            use_audit=req.toggles.use_audit,
            use_intel=req.toggles.use_intel,
            save=False,
            brief_override=req.brief,
            limits=req.limits.model_dump(),
        )
        after = d_planner.run(
            TEST_START,
            budget=req.budget,
            use_trend=req.toggles.use_trend,
            use_audit=req.toggles.use_audit,
            use_intel=req.toggles.use_intel,
            save=False,
            brief_override=req.brief,
            extra_faults=extra_faults,
            limits=req.limits.model_dump(),
        )
    except SystemExit as err:
        raise HTTPException(status_code=400, detail=str(err))

    b_ids = {c["creator_id"]: c["posts"] for c in before["creators"]}
    a_ids = {c["creator_id"]: c["posts"] for c in after["creators"]}
    before = _enrich_plan(before)
    after = _enrich_plan(after)
    niche_map = _creator_niche_labels()
    names = creator_names()
    changes = [
        {
            "creator_id": cid,
            "display_name": names.get(cid) or _human_label(cid, niche_map),
            "before_posts": b_ids.get(cid, 0),
            "after_posts": a_ids.get(cid, 0),
        }
        for cid in sorted(set(b_ids) | set(a_ids))
        if b_ids.get(cid, 0) != a_ids.get(cid, 0)
    ]
    return {"before": before, "after": after, "changes": changes, "fault_applied": extra_faults}


@app.post("/api/plan/ask")
def ask_copilot(req: AskRequest) -> dict[str, Any]:
    toggles = {"use_trend": req.toggles.use_trend, "use_audit": req.toggles.use_audit, "use_intel": req.toggles.use_intel}
    return llm_service.answer_plan_question(
        req.question, req.plan, toggles, req.limits.model_dump(), brief=req.brief
    )


@app.post("/api/plan/approve")
def approve_plan(req: ApproveRequest) -> dict[str, Any]:
    plan = dict(req.plan)
    plan["approved"] = True
    write_json("plan.json", plan)
    return {"approved": True, "plan": plan}


# Scoreboards re-run the walk-forward backtests on every call, which takes over 45s.
# Cache the result by source-file timestamps: first call is slow, later calls are instant.
# No model or planner logic changes.
_SCOREBOARD_LOCK = threading.Lock()
_SCOREBOARD_MEMO: dict[str, dict[str, Any]] = {}
_SCOREBOARD_CACHE_FILE = ROOT / "outputs" / "scoreboards_cache.json"
_SCOREBOARD_SOURCES = [
    "data/creators.csv",
    "data/posts.csv",
    "data/topics.json",
    "outputs/audit.json",
    "outputs/intel.json",
    "outputs/trend.json",
    "outputs/decisions.json",
    "ML/evaluation_and_config.json",
    "AUDIT/evaluation_and_config.json",
    # Code inputs: the walk-forward scoreboards rebuild agent outputs per date,
    # so a change to the backtest or artefact code must invalidate the cache.
    "d_planner.py",
    "walkforward.py",
    "a_trend.py",
    "b_intel.py",
    "c_audit.py",
]


def _scoreboard_key() -> str:
    parts = []
    for rel in _SCOREBOARD_SOURCES:
        path = ROOT / rel
        stamp = path.stat().st_mtime_ns if path.exists() else 0
        parts.append(f"{rel}:{stamp}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:20]


def _read_scoreboard_cache() -> dict[str, Any]:
    try:
        if _SCOREBOARD_CACHE_FILE.exists():
            return json.loads(_SCOREBOARD_CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {}


def _write_scoreboard_cache(payload: dict[str, Any]) -> None:
    try:
        _SCOREBOARD_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _SCOREBOARD_CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(_SCOREBOARD_CACHE_FILE)
    except OSError:
        pass


@app.get("/api/analytics/scoreboards")
def get_scoreboards() -> dict[str, Any]:
    key = _scoreboard_key()
    with _SCOREBOARD_LOCK:
        if key in _SCOREBOARD_MEMO:
            return _SCOREBOARD_MEMO[key]
        disk = _read_scoreboard_cache()
        if disk.get("key") == key and isinstance(disk.get("data"), dict):
            _SCOREBOARD_MEMO[key] = disk["data"]
            return disk["data"]
        data = _compute_scoreboards()
        _SCOREBOARD_MEMO.clear()
        _SCOREBOARD_MEMO[key] = data
        _write_scoreboard_cache({"key": key, "data": data})
        return data


def _compute_scoreboards() -> dict[str, Any]:
    _, posts = load()
    topics = json.loads((ROOT / "data/topics.json").read_text(encoding="utf-8"))
    trend_bt = a_trend.backtest_5_dates(posts, topics, TEST_START)
    planner_bt = d_planner.backtest_5_dates(d_planner.DEFAULT_BUDGET)
    removal = d_planner.auditor_removal_test(d_planner.DEFAULT_BUDGET)
    ml_eval = json.loads((ROOT / "ML" / "evaluation_and_config.json").read_text(encoding="utf-8")) if (ROOT / "ML" / "evaluation_and_config.json").exists() else {}
    audit_eval = json.loads((ROOT / "AUDIT" / "evaluation_and_config.json").read_text(encoding="utf-8")) if (ROOT / "AUDIT" / "evaluation_and_config.json").exists() else {}
    return {
        "trend_5date": trend_bt,
        "planner_5date": planner_bt,
        "auditor_removal_20pct": removal,
        "ml_final_test": ml_eval.get("final_test", []),
        "ml_bootstrap": ml_eval.get("bootstrap_main", {}),
        "audit_20_draws": audit_eval.get("final_eval_20_draws", []),
    }
