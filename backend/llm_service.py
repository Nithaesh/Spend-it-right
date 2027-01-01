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
    telemetry = {"mode": "rule_fallback", "model": model, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "latency_ms": 0.0, "cached": False, "fallback": True}
    if not api_key:
        telemetry["fallback_reason"] = "No API key is set. Used the rule-based fallback."
        return None, telemetry

    key_hash = hashlib.sha256(f"{model}|{system_prompt}|{user_prompt}".encode("utf-8")).hexdigest()[:24]
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    if key_hash in cache:
        entry = cache[key_hash]
        telemetry.update({"mode": "live_llm", "cached": True, "fallback": False,
                          "tokens_in": entry.get("tokens_in", 0), "tokens_out": entry.get("tokens_out", 0)})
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
        telemetry.update({"mode": "live_llm", "fallback": False, "tokens_in": tin,
                          "tokens_out": tout, "cost_usd": cost, "latency_ms": lat_ms})
        return parsed, telemetry
    except Exception as exc:
        telemetry["error"] = str(exc)
        telemetry["fallback"] = True
        telemetry["fallback_reason"] = "The language model call failed. Used the rule-based fallback."
        telemetry["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return None, telemetry


BRIEF_BUDGET_MIN = 1_000
BRIEF_BUDGET_MAX = 10_000_000


def clean_brief(raw: dict[str, Any], topics_dict: dict[str, list[str]], default_budget: int = 1_000_000) -> dict[str, Any]:
    """Validate a parsed brief before it reaches the planner."""
    valid = set(topics_dict.keys())
    topics = []
    for t in raw.get("topics") or []:
        key = str(t).strip()
        if key in valid and key not in topics:
            topics.append(key)
    try:
        budget = int(raw.get("budget") or default_budget)
    except (TypeError, ValueError):
        budget = default_budget
    budget = max(BRIEF_BUDGET_MIN, min(BRIEF_BUDGET_MAX, budget))
    avoid = [str(a).strip()[:60] for a in (raw.get("avoid") or []) if str(a).strip()][:20]
    return {
        "brand": str(raw.get("brand") or "Custom Campaign").strip()[:80],
        "goal": str(raw.get("goal") or "Maximize verified reach").strip()[:120],
        "topics": topics,
        "avoid": avoid,
        "budget": budget,
    }


def parse_brief_with_llm(text: str, default_budget: int = 1_000_000) -> tuple[dict[str, Any], dict[str, Any]]:
    topics_dict = c_audit.read_topics()
    valid_topics = list(topics_dict.keys())
    sys_p = "Extract campaign brief into JSON with keys: brand (str), goal (str), topics (list of valid topic keys), avoid (list of str), budget (int)."
    usr_p = f"Valid topics: {valid_topics}\nDefault budget: {default_budget}\nBrief:\n{text}"
    parsed, tel = _call_chat_json(sys_p, usr_p)
    if parsed and isinstance(parsed, dict) and isinstance(parsed.get("topics"), list):
        out = clean_brief(parsed, topics_dict, default_budget)
        if not out["topics"]:
            out["topics"] = c_audit.parse_brief(text, topics_dict, default_budget)["topics"]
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


def _is_readable_answer(text: str) -> bool:
    """Reject answers that are only a list of numbers or too short to explain anything."""
    s = (text or "").strip()
    words = re.findall(r"[A-Za-z]{2,}", s)
    return len(s) >= 20 and len(words) >= 4


def answer_plan_question(question: str, plan: dict[str, Any], toggles: dict[str, bool],
                         limits: dict[str, Any], brief: dict[str, Any] | None = None) -> dict[str, Any]:
    """Answer user Q&A deterministically via PuLP/audit first, then optionally polish with LLM.

    A budget change re-runs the planner with the SAME custom brief. Only the
    budget changes. The original brief is never silently reset.
    """
    q_low = (question or "").lower()
    m_bud = re.search(r"budget[^\d]*([\d,]{5,})", q_low)
    m_cid = re.search(r"\b(c\d{3})\b", q_low)
    telemetry = {"mode": "deterministic", "cost_usd": 0.0, "latency_ms": 0.0}

    if m_bud:
        new_b = int(m_bud.group(1).replace(",", ""))
        if not (BRIEF_BUDGET_MIN <= new_b <= BRIEF_BUDGET_MAX):
            return {
                "answer": f"Use a budget between ₹{BRIEF_BUDGET_MIN:,} and ₹{BRIEF_BUDGET_MAX:,}. The plan did not change.",
                "telemetry": telemetry,
            }
        try:
            new_p = d_planner.run(TEST_START, new_b, **toggles, save=False, limits=limits,
                                  brief_override=brief)
        except d_planner.PlanError as err:
            return {"answer": str(err) + " The plan did not change.", "telemetry": telemetry}
        answer = (
            f"At ₹{new_b:,}, the optimizer spends ₹{new_p['spent']:,} across {len(new_p['creators'])} creators "
            f"with an 80% expected range of {new_p['total']['low']:,}–{new_p['total']['high']:,} (mid {new_p['total']['mid']:,})."
        )
        if brief:
            answer += " The custom campaign brief is unchanged."
        return {"answer": answer, "suggested_budget": new_b, "preview_plan": new_p,
                "brief_preserved": True, "telemetry": telemetry}

    # Topic exclusion: "exclude the topic skincare", "drop music", "avoid makeup".
    topics_dict = c_audit.read_topics()
    exclude_words = ("exclude", "drop", "remove", "avoid", "skip", "without")
    if any(re.search(rf"\b{w}\b", q_low) for w in exclude_words):
        base_brief = dict(brief) if brief else json.loads((ROOT / "data" / "brief.json").read_text(encoding="utf-8"))
        old_topics = [str(x) for x in (base_brief.get("topics") or [])]
        label = lambda x: x.replace("_", " ")
        matched_topic, matched_label = None, None
        # First match the topics written in the brief (for example "skincare").
        for x in old_topics:
            if re.search(rf"\b{re.escape(label(x).lower())}\b", q_low):
                matched_topic, matched_label = x, label(x)
                break
        # Then match a dataset topic key or keyword (for example "glass skin").
        if matched_topic is None:
            for t in sorted(topics_dict, key=len, reverse=True):
                pat = rf"\b(?:{re.escape(t)}|{re.escape(t.replace('_', ' '))})\b"
                if re.search(pat, q_low):
                    matched_label = label(t)
                    break
        if matched_topic is None:
            brief_names = ", ".join(label(x) for x in old_topics) or "none"
            if matched_label:
                answer = (f"The topic {matched_label} is not in the current brief topics ({brief_names}), so the plan did not change. "
                          f"To remove a topic, name one of these brief topics: {brief_names}.")
            else:
                example = old_topics[0] if old_topics else "skincare"
                answer = (f"I could not find a topic to remove in your question. The current brief topics are: {brief_names}. "
                          f"For example, write: Exclude the topic {label(example)}.")
            return {"answer": answer, "telemetry": telemetry}
        new_topics = [x for x in old_topics if x != matched_topic]
        if not new_topics:
            return {"answer": (f"{matched_label} is the last topic in the brief. The planner needs at least one topic to score creators, "
                              f"so the plan did not change."), "telemetry": telemetry}
        new_brief = {**base_brief, "topics": new_topics}
        used_budget = int(plan.get("budget") or new_brief.get("budget") or d_planner.DEFAULT_BUDGET)
        try:
            new_p = d_planner.run(TEST_START, used_budget, **toggles, save=False, limits=limits, brief_override=new_brief)
        except d_planner.PlanError as err:
            return {"answer": str(err) + " The plan did not change.", "telemetry": telemetry}
        before = ", ".join(label(x) for x in old_topics) or "none"
        after = ", ".join(label(x) for x in new_topics) or "none"
        answer = (
            f"Done. I removed {matched_label} from the brief topics. "
            f"Topics before: {before}. Topics now: {after}. "
            f"The planner re-scored all creators with this narrower brief at ₹{used_budget:,}. "
            f"It spends ₹{new_p['spent']:,} across {len(new_p['creators'])} creators. "
            f"The likely 28-day reach is {new_p['total']['low']:,} to {new_p['total']['high']:,} views "
            f"(mid {new_p['total']['mid']:,}). "
            f"Creators that no longer match the brief drop out of the plan. Open the preview to see the new mix."
        )
        return {"answer": answer, "preview_plan": new_p, "brief_updated": True, "excluded_topic": matched_topic,
                "brief": new_brief, "telemetry": telemetry}

    # Risk tolerance: "set risk tolerance low", "be more conservative", "take more risk".
    risk_phrases = ("risk tolerance", "risk aversion", "risk appetite", "risk level",
                    "more conservative", "less risky", "safer", "take more risk", "more aggressive")
    if any(p in q_low for p in risk_phrases) and not re.search(r"\bcreator\b|\brisk of\b|\bhighest risk\b|\bhow risky\b", q_low):
        if re.search(r"\b(low|small|cautious|conservative|safe|safer|less)\b", q_low):
            level, risk_aversion = "low", 0.15
        elif re.search(r"\b(high|large|aggressive|bold|more|risky|riskier)\b", q_low):
            level, risk_aversion = "high", 0.0
        else:
            level, risk_aversion = "medium", float(d_planner.SCORE_DEFAULTS["risk_aversion"])
        try:
            new_p = d_planner.run(TEST_START, int(plan.get("budget") or d_planner.DEFAULT_BUDGET), **toggles,
                                  save=False, limits=limits, brief_override=brief,
                                  score_params={"risk_aversion": risk_aversion})
        except d_planner.PlanError as err:
            return {"answer": str(err) + " The plan did not change.", "telemetry": telemetry}
        answer = (
            f"Done. Risk tolerance is now {level}. "
            f"Before ranking creators, the planner subtracts {risk_aversion:.2f} times the gap between the high and low "
            f"reach estimate from each creator's expected reach. A larger penalty picks safer, more predictable creators. "
            f"At ₹{new_p['budget']:,}, the plan spends ₹{new_p['spent']:,} across {len(new_p['creators'])} creators. "
            f"The likely 28-day reach is {new_p['total']['low']:,} to {new_p['total']['high']:,} views "
            f"(mid {new_p['total']['mid']:,}). Open the preview to see the new mix."
        )
        if brief:
            answer += " The custom campaign brief is unchanged."
        return {"answer": answer, "preview_plan": new_p, "risk_tolerance": level,
                "risk_aversion": risk_aversion, "brief_preserved": True, "telemetry": telemetry}

    named_matches = [
        c for c in plan.get("creators", [])
        if len(str(c.get("display_name") or "").strip()) >= 3
        and str(c["display_name"]).lower() in q_low
    ]
    if m_cid or named_matches:
        cid_q = m_cid.group(1) if m_cid else named_matches[0]["creator_id"]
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

    sys_p = (
        "You answer a brand manager's question about a creator spending plan. "
        "Reply as JSON {\"answer\": \"...\"}. Write 2 to 4 short, plain sentences that a non-expert can follow. "
        "Put each number next to the words that explain it. Never reply with a list of bare numbers. "
        "Money is in Indian rupees; write rupees, not dollars. "
        "Use ONLY numbers present in the plan summary. If the summary does not hold the answer, say so in one sentence."
    )
    summary = {"budget": plan.get("budget"), "spent": plan.get("spent"), "n_creators": len(plan.get("creators", [])), "total": plan.get("total"), "disagreements": plan.get("disagreements", [])[:3]}
    parsed, tel = _call_chat_json(sys_p, json.dumps({"question": question, "plan": summary}))
    if parsed and isinstance(parsed.get("answer"), str) and _is_readable_answer(parsed["answer"]):
        return {"answer": parsed["answer"], "telemetry": tel}
    return {
        "answer": f"Current plan spends ₹{plan.get('spent', 0):,} across {len(plan.get('creators', []))} creators (80% range {plan.get('total', {}).get('low', 0):,}–{plan.get('total', {}).get('high', 0):,}). Ask about a creator ID (e.g. 'Why not c033?') or a new budget (e.g. 'Cut budget to 600000'). Rule-based answer: the language model is not available.",
        "telemetry": {**tel, "mode": "rule_fallback", "fallback": True},
    }
