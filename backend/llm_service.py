"""Unified LLM service with JSON caching, cost/latency telemetry, and number-grounding guardrails."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

import c_audit
import d_planner
from common import ROOT, TEST_START

CACHE_PATH = ROOT / "AUDIT" / "llm_cache.json"


def _load_env_file() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def llm_status() -> dict[str, Any]:
    _load_env_file()
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    key = (os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or gemini_key).strip()
    default_url = (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        if gemini_key or "gemini" in os.getenv("LLM_MODEL", "").lower()
        else "https://api.openai.com/v1/chat/completions"
    )
    default_model = "gemini-2.5-flash" if gemini_key else "gpt-4o-mini"
    return {
        "configured": bool(key),
        "model": os.getenv("LLM_MODEL") or default_model,
        "base_url": os.getenv("LLM_BASE_URL") or default_url,
    }


def _call_chat_json(system_prompt: str, user_prompt: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    _load_env_file()
    st = llm_status()
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    api_key = (os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or gemini_key).strip()
    model = st["model"]
    base_url = st["base_url"]
    telemetry = {"mode": "rule_fallback", "model": model, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "latency_ms": 0.0, "cached": False}
    if not api_key:
        return None, telemetry

    key_hash = hashlib.sha256(f"{model}|{system_prompt}|{user_prompt}".encode("utf-8")).hexdigest()[:24]
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    if key_hash in cache:
        entry = cache[key_hash]
        telemetry.update({"mode": "live_llm", "cached": True, "tokens_in": entry.get("tokens_in", 0), "tokens_out": entry.get("tokens_out", 0)})
        return entry.get("data"), telemetry

    t0 = time.perf_counter()
    req = urllib.request.Request(
        base_url,
        data=json.dumps({
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            "temperature": 0.0,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        raw_content = body["choices"][0]["message"]["content"].strip()
        if raw_content.startswith("```"):
            raw_content = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_content, flags=re.I | re.S).strip()
        parsed = json.loads(raw_content)
        usage = body.get("usage", {})
        tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = round((tin * 0.15 + tout * 0.60) / 1_000_000, 6)
        lat_ms = round((time.perf_counter() - t0) * 1000, 1)
        cache[key_hash] = {"data": parsed, "model": model, "tokens_in": tin, "tokens_out": tout, "cost_usd": cost}
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, indent=1), encoding="utf-8")
        telemetry.update({"mode": "live_llm", "tokens_in": tin, "tokens_out": tout, "cost_usd": cost, "latency_ms": lat_ms})
        return parsed, telemetry
    except Exception as exc:
        telemetry["error"] = str(exc)
        telemetry["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return None, telemetry


def parse_brief_with_llm(text: str, default_budget: int = 1_000_000) -> tuple[dict[str, Any], dict[str, Any]]:
    topics_dict = c_audit.read_topics()
    valid_topics = list(topics_dict.keys())
    sys_p = "Extract campaign brief into JSON with keys: brand (str), goal (str), topics (list of valid topic keys), avoid (list of str), budget (int)."
    usr_p = f"Valid topics: {valid_topics}\nDefault budget: {default_budget}\nBrief:\n{text}"
    parsed, tel = _call_chat_json(sys_p, usr_p)
    if parsed and isinstance(parsed.get("topics"), list):
        clean_topics = [t for t in parsed["topics"] if t in topics_dict] or c_audit.parse_brief(text, topics_dict, default_budget)["topics"]
        out = {
            "brand": str(parsed.get("brand", "Custom Campaign"))[:80],
            "goal": str(parsed.get("goal", "Maximize verified reach"))[:120],
            "topics": clean_topics,
            "avoid": [str(a) for a in parsed.get("avoid", [])],
            "budget": int(parsed.get("budget") or default_budget),
        }
        return out, tel
    return c_audit.parse_brief(text, topics_dict, default_budget), tel


def resolve_disagreements_with_llm(decisions: list[dict[str, Any]], use_live_llm: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Optionally refine flagged conflict decisions via LLM with strict validate_numbers() guardrail."""
    tel_total = {"mode": "rule_fallback", "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "latency_ms": 0.0, "guardrail_rejections": 0}
    if not use_live_llm or not llm_status()["configured"] or not decisions:
        return decisions, tel_total

    out = []
    for d in decisions:
        nums = [float(m.group(0).replace(",", "")) for m in re.finditer(r"\d+(?:\.\d+)?", d.get("reason", ""))]
        sys_p = "You are Campaign Auditor. Choose action in ['keep','cap1','discount','exclude'] and write a 1-sentence reason using ONLY numbers from the provided evidence."
        usr_p = json.dumps({"creator_id": d["creator_id"], "rule_suggestion": d["action"], "evidence": d["reason"]})
        parsed, tel = _call_chat_json(sys_p, usr_p)
        tel_total["tokens_in"] += tel["tokens_in"]
        tel_total["tokens_out"] += tel["tokens_out"]
        tel_total["cost_usd"] = round(tel_total["cost_usd"] + tel["cost_usd"], 6)
        tel_total["latency_ms"] = round(tel_total["latency_ms"] + tel["latency_ms"], 1)
        if parsed and parsed.get("action") in c_audit.VALID_ACTIONS and isinstance(parsed.get("reason"), str):
            errs = c_audit.validate_numbers(parsed["reason"], nums)
            if not errs:
                tel_total["mode"] = "live_llm"
                out.append({"creator_id": d["creator_id"], "action": parsed["action"], "reason": parsed["reason"], "by": f"llm:{tel['model']}"})
                continue
            tel_total["guardrail_rejections"] += 1
        out.append(d)
    return out, tel_total


def answer_plan_question(question: str, plan: dict[str, Any], toggles: dict[str, bool], limits: dict[str, Any]) -> dict[str, Any]:
    """Answer user Q&A deterministically via PuLP/audit first, then optionally polish with LLM."""
    q_low = (question or "").lower()
    m_bud = re.search(r"budget[^\d]*([\d,]{5,})", q_low)
    m_cid = re.search(r"\b(c\d{3})\b", q_low)
    telemetry = {"mode": "deterministic", "cost_usd": 0.0, "latency_ms": 0.0}

    if m_bud:
        new_b = int(m_bud.group(1).replace(",", ""))
        new_p = d_planner.run(TEST_START, new_b, **toggles, save=False, limits=limits)
        answer = (
            f"At ₹{new_b:,}, the optimizer spends ₹{new_p['spent']:,} across {len(new_p['creators'])} creators "
            f"with an 80% expected range of {new_p['total']['low']:,}–{new_p['total']['high']:,} (mid {new_p['total']['mid']:,})."
        )
        return {"answer": answer, "suggested_budget": new_b, "preview_plan": new_p, "telemetry": telemetry}

    if m_cid or any(c.get("display_name", "").lower() in q_low for c in plan.get("creators", [])):
        cid_q = m_cid.group(1) if m_cid else next(
            (c["creator_id"] for c in plan.get("creators", []) if c.get("display_name", "").lower() in q_low), ""
        )
        in_plan = [r for r in plan.get("creators", []) if r["creator_id"] == cid_q]
        in_rej = [r for r in plan.get("rejected", []) if r["creator_id"] == cid_q]
        if in_plan:
            r = in_plan[0]
            name = r.get("display_name", cid_q)
            answer = f"{name} is backed for {r['posts']} post(s) (₹{r['amount']:,}): {r['reason']}"
        elif in_rej:
            r = in_rej[0]
            name = r.get("display_name", cid_q)
            answer = f"{name} was rejected: {r['why']}."
        else:
            answer = f"{cid_q} was not eligible under the current brief fit (>=0.50) and recent activity (>=3 posts in 28 days) rules."
        return {"answer": answer, "telemetry": telemetry}

    sys_p = "Answer the brand manager's question concisely in JSON {\"answer\": \"...\"} using ONLY numbers present in the plan summary."
    summary = {"budget": plan.get("budget"), "spent": plan.get("spent"), "n_creators": len(plan.get("creators", [])), "total": plan.get("total"), "disagreements": plan.get("disagreements", [])[:3]}
    parsed, tel = _call_chat_json(sys_p, json.dumps({"question": question, "plan": summary}))
    if parsed and isinstance(parsed.get("answer"), str):
        return {"answer": parsed["answer"], "telemetry": tel}
    return {
        "answer": f"Current plan spends ₹{plan.get('spent', 0):,} across {len(plan.get('creators', []))} creators (80% range {plan.get('total', {}).get('low', 0):,}–{plan.get('total', {}).get('high', 0):,}). Ask about a creator ID (e.g. 'Why not c033?') or a new budget (e.g. 'Cut budget to 600000').",
        "telemetry": telemetry,
    }
