"""Person D's screen. Run: streamlit run app.py"""
import pandas as pd
import streamlit as st
import d_planner
from common import ROOT, TEST_START, creator_name, read_json, write_json

st.set_page_config(page_title="Spend It Right", layout="wide")
st.title("Spend It Right")
st.caption("FAKE data: for building and testing only")

with st.sidebar:
    st.header("Agents")
    toggles = {"use_trend": st.toggle("Trend agent", True), "use_audit": st.toggle("Audit agent", True),
               "use_intel": st.toggle("Intel agent", True)}
    samples = [n for n in ("trend.json", "intel.json", "audit.json") if not (ROOT / "outputs" / n).exists()]
    if samples:
        st.warning("Using frozen samples: " + ", ".join(samples))

budget = st.number_input("Budget (₹)", 20_000, 5_000_000, d_planner.DEFAULT_BUDGET, 50_000)

if st.button("Generate Plan", type="primary"):
    st.session_state.pop("plan", None)
    try:
        with st.spinner("Optimizing..."):
            st.session_state.plan = d_planner.run(TEST_START, budget, **toggles)
    except SystemExit as err:
        st.error(str(err))

plan = st.session_state.get("plan")
if not plan:
    st.info("Set a budget and press Generate Plan.")
    st.stop()
if plan["budget"] != budget or plan["toggles"] != toggles:
    st.warning("Settings changed. Press Generate Plan to update the results below.")

total = plan["total"]
a, b, c = st.columns(3)
a.metric("Total spend", f"₹{plan['spent']:,}")
a.caption(f"₹{plan['remaining']:,} remaining")
b.metric("Creators backed", len(plan["creators"]))
c.metric("Expected range (80%)", f"{total['low']:,} – {total['high']:,}")
c.caption(f"Middle estimate {total['mid']:,}")
if not all(plan["toggles"].values()):
    same = plan["total_on_intel"]
    st.caption(f"Scored with intel estimates for comparison: {same['low']:,} – {same['high']:,} "
               f"(middle {same['mid']:,})")

st.subheader("Spending plan")
names_map = {r["creator_id"]: r.get("creator_name") or creator_name(r["creator_id"]) for r in plan["creators"] + plan["rejected"]}
name_of = lambda cid: names_map.get(cid) or creator_name(cid)
table = pd.DataFrame(plan["creators"]).assign(creator_name=lambda d: d["creator_id"].map(name_of))
names = {"creator_name": "Creator", "followers": "Followers", "posts": "Posts", "price_per_post": "₹ per post",
         "amount": "Cost (₹)", "expected": "Expected result", "low": "Low / post", "high": "High / post",
         "audit_risk": "Audit risk", "reason": "Reason"}
st.dataframe(table[list(names)].rename(columns=names), hide_index=True)

st.subheader("Strongest rejected candidates")
rejected = pd.DataFrame(plan["rejected"])
if not rejected.empty:
    rejected["creator_name"] = rejected["creator_id"].map(name_of)
st.dataframe(rejected[["creator_name", "followers", "price_per_post", "why"]] if not rejected.empty else rejected,
             hide_index=True)
st.subheader("Disagreements and risk notes")
for d in plan["disagreements"]:
    st.markdown(f"- **{', '.join(name_of(i) for i in d['creators'])}**: {d['detail']}. _{d['settled']}_")
if not plan["disagreements"]:
    st.caption("No disagreements detected for these settings.")
for note in plan["risk_notes"]:
    st.markdown(f"- {note}")
with st.expander("What would change the plan"):
    st.dataframe(pd.DataFrame(plan["what_would_change_it"]), hide_index=True)
with st.expander("Trending topics"):
    st.dataframe(pd.DataFrame(read_json("trend.json")["topics"]), hide_index=True)

if plan["approved"]:
    st.success("Plan approved")
elif st.button("Approve plan"):
    plan["approved"] = True
    write_json("plan.json", plan)
    st.rerun()
