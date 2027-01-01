"""Run before every merge. Fails if an output breaks the agreed format or a limit."""
from common import read_json
from contracts import validate_artifacts

NEED = {"trend.json": ("topics", {"topic", "past_posts", "predicted_posts", "growth", "rank"}),
        "intel.json": ("creators", {"creator_id", "usual", "low", "mid", "high", "mean"}),
        "audit.json": ("creators", {"creator_id", "risk", "fit", "reasons"}),
        "plan.json": ("creators", {"creator_id", "posts", "amount", "low", "high", "publish_chance", "reasons"})}
for name, (key, fields) in NEED.items():
    rows = read_json(name)[key]
    assert rows, f"{name}: empty"
    for row in rows:
        assert fields <= row.keys(), f"{name}: missing {fields - row.keys()}"
assert all(r["low"] <= r["mid"] <= r["high"] for r in read_json("intel.json")["creators"]), "intel: range order"
plan = read_json("plan.json")
assert plan["spent"] <= plan["budget"] and len(plan["creators"]) >= 4
assert all(r["posts"] <= 3 and r["amount"] <= 0.35 * plan["budget"] for r in plan["creators"])
assert sum(r["followers"] >= 1_000_000 for r in plan["creators"]) <= 2
validate_artifacts()
print("All outputs match the contract")
