"""Validated output contracts for the three agents and the planner.

The JSON files keep their existing field names (API compatibility). These
models add validation and the missing agent identity, data cutoff and model
version fields when a contract check runs.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from common import ROOT

AGENT_VERSIONS = {
    "trend_scout": "a_trend.py (LightGBM L1 + Ridge, 8-week features)",
    "influencer_intel": "ML/models.pkl (LightGBM L1/quantile + CQR + Duan smearing)",
    "campaign_auditor": "AUDIT/models.pkl (calibrated noisy-OR blend)",
}


class TrendTopic(BaseModel):
    topic: str
    past_posts: int = Field(ge=0)
    predicted_posts: int = Field(ge=0)
    growth: float = Field(gt=0)
    rank: int = Field(ge=1)


class TrendOutput(BaseModel):
    agent: str = "trend_scout"
    model_version: str = AGENT_VERSIONS["trend_scout"]
    as_of: str
    data_cutoff: str
    topics: list[TrendTopic]

    @model_validator(mode="after")
    def ranks_are_unique(self):
        ranks = [t.rank for t in self.topics]
        if ranks and sorted(ranks) != list(range(1, len(ranks) + 1)):
            raise ValueError("Trend ranks must be 1..N without gaps")
        return self


class IntelCreator(BaseModel):
    creator_id: str
    usual: float = Field(ge=0)
    low: float = Field(ge=0)
    mid: float = Field(ge=0)
    high: float = Field(ge=0)
    mean: float = Field(ge=0)

    @model_validator(mode="after")
    def interval_is_ordered(self):
        if not (self.low <= self.mid <= self.high):
            raise ValueError(f"{self.creator_id}: need low <= mid <= high")
        return self


class IntelOutput(BaseModel):
    agent: str = "influencer_intel"
    model_version: str = AGENT_VERSIONS["influencer_intel"]
    as_of: str
    data_cutoff: str
    creators: list[IntelCreator]


class AuditCreator(BaseModel):
    creator_id: str
    risk: float = Field(ge=0, le=1)
    fit: float = Field(ge=0, le=1)
    reasons: list[str] = Field(default_factory=list)


class AuditOutput(BaseModel):
    agent: str = "campaign_auditor"
    model_version: str = AGENT_VERSIONS["campaign_auditor"]
    as_of: str
    data_cutoff: str
    creators: list[AuditCreator]


class DecisionRecord(BaseModel):
    creator_id: str
    action: str
    reason: str
    by: str = "rule_fallback"

    @field_validator("action")
    @classmethod
    def action_is_valid(cls, value: str) -> str:
        if value not in {"keep", "cap1", "discount", "exclude"}:
            raise ValueError(f"Unknown decision action: {value}")
        return value


class DecisionsOutput(BaseModel):
    decisions: list[DecisionRecord]


class PlanCreator(BaseModel):
    creator_id: str
    followers: int = Field(ge=0)
    price_per_post: int = Field(ge=0)
    posts: int = Field(ge=1, le=3)
    amount: int = Field(ge=0)
    low: float = Field(ge=0)
    mid: float = Field(ge=0)
    high: float = Field(ge=0)
    expected: float = Field(ge=0)
    publish_chance: list[float]
    audit_risk: float | None = None
    trend_factor: float = Field(gt=0)
    reason: str
    reasons: list[str] = Field(default_factory=list)


class PlanOutput(BaseModel):
    as_of: str
    budget: int = Field(gt=0)
    spent: int = Field(ge=0)
    creators: list[PlanCreator]
    total: dict[str, int]
    rejected: list[dict[str, Any]]
    disagreements: list[dict[str, Any]]
    risk_notes: list[str]
    toggles: dict[str, bool]
    approved: bool

    @model_validator(mode="after")
    def hard_rules(self):
        if self.spent > self.budget:
            raise ValueError("Plan spends more than the budget")
        if len({c.creator_id for c in self.creators}) < 4:
            raise ValueError("Plan needs at least 4 creators")
        if sum(c.followers >= 1_000_000 for c in self.creators) > 2:
            raise ValueError("Plan has more than 2 creators with 1M+ followers")
        for c in self.creators:
            if not (c.low <= c.mid <= c.high):
                raise ValueError(f"{c.creator_id}: intel interval is not ordered")
            if c.amount != c.posts * c.price_per_post:
                raise ValueError(f"{c.creator_id}: amount does not match the rate card")
            if c.amount > 0.35 * self.budget + 1e-6:
                raise ValueError(f"{c.creator_id}: over the 35% share cap")
        return self


def _read(rel: str) -> dict[str, Any]:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def validate_artifacts() -> dict[str, int]:
    """Validate the four agent outputs. Raises ValueError on a contract break."""
    trend_raw = _read("outputs/trend.json")
    intel_raw = _read("outputs/intel.json")
    audit_raw = _read("outputs/audit.json")
    decisions_raw = _read("outputs/decisions.json")

    trend = TrendOutput(**trend_raw, data_cutoff=trend_raw.get("as_of", ""))
    intel = IntelOutput(**intel_raw, data_cutoff=intel_raw.get("as_of", ""))
    audit = AuditOutput(**audit_raw, data_cutoff=audit_raw.get("as_of", ""))
    decisions = DecisionsOutput(**decisions_raw)
    return {
        "topics": len(trend.topics),
        "intel_creators": len(intel.creators),
        "audit_creators": len(audit.creators),
        "decisions": len(decisions.decisions),
    }
