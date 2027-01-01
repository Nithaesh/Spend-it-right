"""FastAPI endpoint and LLM guardrail tests."""
import json

from fastapi.testclient import TestClient

from backend.main import app
from common import ROOT

client = TestClient(app)


def test_health_and_default_brief():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["n_creators"] > 0

    b = client.get("/api/brief/default")
    assert b.status_code == 200
    assert "brief" in b.json()


def test_generate_stress_test_and_ask():
    gen = client.post("/api/plan/generate", json={"budget": 1_000_000})
    assert gen.status_code == 200
    plan = gen.json()["plan"]
    assert plan["spent"] <= 1_000_000
    assert len(plan["creators"]) >= 4
    assert len(plan["flip_points"]) == len(plan["creators"])

    target_cid = plan["creators"][0]["creator_id"]
    st_res = client.post("/api/plan/stress-test", json={"budget": 1_000_000, "fault_creator_id": target_cid, "fault_type": "spike"})
    assert st_res.status_code == 200
    assert any(c["creator_id"] == target_cid and c["after_posts"] == 0 for c in st_res.json()["changes"])

    ask_res = client.post("/api/plan/ask", json={"question": "Cut budget to 600000", "plan": plan})
    assert ask_res.status_code == 200
    assert ask_res.json()["suggested_budget"] == 600000


def test_generate_rejects_zero_budget():
    r = client.post("/api/plan/generate", json={"budget": 0})
    assert r.status_code == 400
    assert "positive" in r.json()["detail"].lower()


def test_ask_keeps_the_custom_brief_on_a_budget_change():
    plan = json.loads((ROOT / "outputs" / "plan.json").read_text(encoding="utf-8"))
    brief = json.loads((ROOT / "data" / "brief.json").read_text(encoding="utf-8"))
    brief = {**brief, "brand": "My Custom Brand", "goal": "Launch a new SPF line"}
    r = client.post("/api/plan/ask", json={
        "question": "Cut budget to 600000",
        "plan": plan,
        "brief": brief,
        "limits": {"min_creators": 4, "max_mega": 2, "max_posts": 3, "max_share": 0.35},
    })
    assert r.status_code == 200
    body = r.json()
    assert body["suggested_budget"] == 600000
    assert body["brief_preserved"] is True
    assert body["preview_plan"]["budget"] == 600000
    assert "brief is unchanged" in body["answer"]


def test_health_reports_llm_status():
    r = client.get("/api/health")
    body = r.json()
    assert body["is_mock_data"] is False
    assert set(body["llm"]) >= {"configured", "model"}
