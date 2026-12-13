"""sim_view.py - shows simulation results (scenario table + timing charts) on any page."""

import streamlit as st

from charts import state_segments, timing_chart

VIOL_TEXT = {"both_directions": "slider forward + backward together",
             "into_end_switch": "slider driven into a pressed end button",
             "outputs_in_fault": "output on in FAULT 900"}


def show_sim_results(data: dict | None, key: str = "sim") -> None:
    if not data or not data.get("scenarios"):
        st.info("No per-scan trace for this result.")
        return
    rows = []
    for s in data["scenarios"]:
        viol = {k: v for k, v in s.get("violations", {}).items() if v}
        rows.append({"scenario": s["name"], "type": s["expect"], "result": "⏭ SKIPPED" if s.get("skipped") else ("✅ PASS" if s["ok"] else "❌ FAIL"),
                     "safety": "✅ none" if not viol else "❌ " + ", ".join(f"{VIOL_TEXT.get(k, k)} ×{v}"
                                                                         for k, v in viol.items()),
                     "seconds": s["seconds"], "reason": s["reason"]})
    st.dataframe(rows, hide_index=True, width="stretch")
    if any(r["safety"].startswith("❌") for r in rows):
        st.error("SAFETY VIOLATION seen by the fake machine. This program must not go to the real machine.")

    names = [s["name"] for s in data["scenarios"] if s.get("trace")]
    if not names:
        return
    pick = st.selectbox("Timing chart for scenario", names, key=f"{key}_pick")
    sc = next(s for s in data["scenarios"] if s["name"] == pick)
    chart = timing_chart(sc.get("trace", []), f"{pick} – states and outputs (every PLC scan)")
    if chart is None:
        st.info("Empty trace.")
        return
    st.altair_chart(chart, width="stretch")
    with st.expander("State table"):
        st.dataframe([{"state": r["label"], "entered at (s)": r["start"], "lasted (s)": r["seconds"]}
                      for r in state_segments(sc["trace"])], hide_index=True)
