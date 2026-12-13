"""Generate page: request -> generate, check, build, simulate (SIM project only)."""

import difflib
import time
from pathlib import Path

import streamlit as st

from config import load_settings
from generate import PLC_FILE
from jobs import current_job, start_job

settings, cfg_error = load_settings()
ai = settings.ai
job = current_job()
busy = job is not None and job.running

st.title("🛠 Generate")
st.caption("Generate → check → build → simulate (SIM project only). The real Pi is never touched here.")
if cfg_error:
    st.warning(cfg_error)
fallback = f", fallback **{ai.fallback_provider} / {ai.fallback_model}**" if ai.fallback_enabled else ""
st.markdown(f"AI: **{ai.provider} / {ai.model}**{fallback} · max {ai.max_tries} tries · "
            f"change in **AI settings**")

request = st.text_area("What should the machine do differently?",
                       placeholder="e.g. make the drilling time 5 seconds", disabled=busy)
if st.button("Run", type="primary", disabled=busy):
    if not request.strip():
        st.warning("Type a request first.")
    elif not start_job(request.strip(), ai=ai, eng=settings.engineering):
        st.warning("A run is already going.")
    else:
        st.rerun()

if job is None:
    st.info("Type a request and press Run. One run takes about 1.5–3 minutes per try. CODESYS must be closed.")
    st.stop()

# ------------------------------------------------------------------ live log
st.subheader(f"Request: {job.request}")
if busy:
    st.write(f"⏳ Running … {time.time() - job.started:.0f} s")
st.code("\n".join(job.log) or "starting …", language="text")
if busy:
    time.sleep(1)
    st.rerun()

# ------------------------------------------------------------------ results
if job.error:
    st.error(f"The agent crashed: {job.error}")
    st.stop()

res = job.result
color = {"PASS": "green", "FAIL": "red", "STOPPED": "orange"}.get(res["status"], "gray")
st.markdown(f"### Result: :{color}[{res['status']}] – {res['reason']} ({res['seconds']} s)")
st.caption(f"Saved in {res['run_dir']}")

rows = [{
    "try": t["try"],
    "model": t.get("model", ""),
    "AI s": t.get("ai_seconds", ""),
    "tokens in/out": f"{t.get('input_tokens') or '–'}/{t.get('output_tokens') or '–'}",
    "risk": t.get("risk", ""),
    "failed at": t.get("stage_failed", "—" if t.get("sim") == "PASS" else ""),
    "build errors": t.get("build_errors", ""),
    "simulation": t.get("sim", ""),
    "reason": t.get("sim_reason", "") or "; ".join(t.get("text_checks", [])),
} for t in res["tries"]]
st.dataframe(rows, hide_index=True, width="stretch")

RISK = {"constants": ("🟢", "only constant values changed"), "logic": ("🟡", "logic changed, same structure"),
        "structure": ("🟠", "new/removed states, variables or timers – review carefully"), "none": ("⚪", "no change")}
last_try = res["tries"][-1] if res["tries"] else {}
if last_try.get("risk"):
    icon, text = RISK.get(last_try["risk"], ("", ""))
    st.markdown(f"**Risk of the last version:** {icon} **{last_try['risk']}** – {text}  \n"
                f"<small>{'; '.join(last_try.get('risk_reasons', []))} · code hash `{last_try.get('code_hash', '')}`</small>",
                unsafe_allow_html=True)
for w in last_try.get("warnings", []):
    st.warning(f"Check warning: {w}")
for w in last_try.get("new_warnings", []):
    st.warning(f"NEW compiler warning: {w}")

for t in res["tries"]:
    if t.get("explanation"):
        with st.expander(f"Try {t['try']}: what the AI says it changed"):
            st.markdown(t["explanation"])

last = Path(res["run_dir"]) / f"try{len(res['tries'])}" / "PLC_PRG.st"
if last.exists():
    old = PLC_FILE.read_text(encoding="utf-8").splitlines()
    new = last.read_text(encoding="utf-8").splitlines()
    diff = "\n".join(difflib.unified_diff(old, new, "PLC_PRG (current)", f"PLC_PRG (try {len(res['tries'])})",
                                          lineterm="", n=2))
    st.subheader("Code changes")
    st.code(diff or "(no changes)", language="diff")

st.divider()
st.button("Deploy to Pi", disabled=True,
          help="Stage 5 is not built yet. It will need you to type 'yes' before anything goes to the Pi.")
st.caption("Deploy to Pi: stage 5, not built yet.")
