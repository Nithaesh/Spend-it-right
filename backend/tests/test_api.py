"""FastAPI endpoint and LLM guardrail tests."""
from fastapi.testclient import TestClient

from backend.main import app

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
