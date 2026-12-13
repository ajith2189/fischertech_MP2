"""Generate page: request -> generate, check, build, simulate (SIM project only)."""

import difflib
import json
import time
from pathlib import Path

import streamlit as st

from config import SimulationSettings, load_settings, save_settings
from generate import PLC_FILE
from approvals import ApprovalError, approve, decision, reject
from jobs import current_job, start_job
from sim_view import show_sim_results
from templates import TEMPLATES, placeholders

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

with st.expander("📋 Start from a template"):
    names = [t[0] for t in TEMPLATES]
    tpl_name = st.selectbox("Template", names, disabled=busy)
    tpl_text = dict(TEMPLATES)[tpl_name]
    values = {p: st.text_input(p, key=f"tpl_{p}", disabled=busy) for p in placeholders(tpl_text)}
    if st.button("Use this template", disabled=busy):
        missing = [p for p, v in values.items() if not v.strip()]
        if missing:
            st.warning("Fill in: " + ", ".join(missing))
        else:
            st.session_state["req"] = tpl_text.format(**{p: v.strip() for p, v in values.items()})
            st.rerun()

request = st.text_area("What should the machine do differently?", key="req",
                       placeholder="e.g. make the drilling time 5 seconds", disabled=busy)
enabled = [s.name for s in settings.simulation.scenarios if s.enabled]
with st.expander(f"Expected state path and tests for this run ({len(enabled)} scenarios: {', '.join(enabled)})"):
    path_text = st.text_input("Expected state path (only for this run)",
                              ", ".join(map(str, settings.simulation.expected_path)), disabled=busy,
                              help="Change it if your request adds or removes a state. "
                                   "Scenarios are set on the Simulation & tests page.")
if st.button("Run", type="primary", disabled=busy):
    try:
        path = [int(x) for x in path_text.replace(";", ",").split(",") if x.strip()]
        SimulationSettings(**{**settings.simulation.model_dump(), "expected_path": path})   # validates
    except ValueError as e:      # also pydantic's ValidationError
        path = None
        st.error(f"Expected path is not valid: {e}")
    if path is None:
        pass
    elif not request.strip():
        st.warning("Type a request first.")
    elif not start_job(request.strip(), ai=ai, eng=settings.engineering, simcfg=settings.simulation, path=path):
        st.warning("A job is already running.")
    else:
        st.rerun()

if job is None or job.kind != "run":
    if busy:
        st.info("The Simulation & tests page is running a job; wait until it is finished.")
    else:
        st.info("Type a request and press Run. One run takes about 2–4 minutes per try. CODESYS must be closed.")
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
    "path from": t.get("path_source", ""),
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
if last_try.get("path_note"):
    st.info(f"Expected path: {', '.join(map(str, last_try.get('path', [])))} – {last_try['path_note']}")
if res.get("path_needs_confirm"):
    saved = settings.simulation.expected_path
    st.warning("The simulation passed with an expected path **proposed by the AI**. Check that this is what "
               "one workpiece should really do before you trust the result.\n\n"
               f"- saved path: `{', '.join(map(str, saved))}`\n- AI path: `{', '.join(map(str, res['path']))}`")
    if res["path"] == saved:
        st.success("Confirmed – this is now the saved expected path.")
    elif st.button("✅ Confirm: save the AI path as the expected path"):
        save_settings(settings.model_copy(update={"simulation": settings.simulation.model_copy(
            update={"expected_path": res["path"]})}))
        st.rerun()
for w in last_try.get("warnings", []):
    st.warning(f"Check warning: {w}")
for w in last_try.get("new_warnings", []):
    st.warning(f"NEW compiler warning: {w}")

for t in res["tries"]:
    if t.get("explanation"):
        with st.expander(f"Try {t['try']}: what the AI says it changed"):
            st.markdown(t["explanation"])

sim_json = Path(res["run_dir"]) / f"try{len(res['tries'])}" / "sim_result.json"
if sim_json.exists():
    st.subheader(f"Simulation of try {len(res['tries'])}")
    show_sim_results(json.loads(sim_json.read_text(encoding="utf-8")), key="gen")

last = Path(res["run_dir"]) / f"try{len(res['tries'])}" / "PLC_PRG.st"
if last.exists():
    old = PLC_FILE.read_text(encoding="utf-8").splitlines()
    new = last.read_text(encoding="utf-8").splitlines()
    diff = "\n".join(difflib.unified_diff(old, new, "PLC_PRG (current)", f"PLC_PRG (try {len(res['tries'])})",
                                          lineterm="", n=2))
    st.subheader("Code changes")
    st.code(diff or "(no changes)", language="diff")

# ------------------------------------------------------------------ reviewer (advice only)
if res.get("review"):
    rv = res["review"]
    text = f"**Reviewer ({rv.get('model', '')}, advice only): {rv['verdict']}**\n\n" + \
           "\n".join(f"- {n}" for n in rv["notes"])
    (st.success if rv["verdict"] == "ok" else st.warning)(text)

# ------------------------------------------------------------------ decision (R11: hash gate)
st.divider()
st.subheader("Decision")
dec = decision(res["run_dir"])
if dec:
    icon = "✅" if dec["decision"] == "APPROVED" else "⛔"
    st.markdown(f"{icon} **{dec['decision']}** by {dec['user']} at {dec['time']}"
                + (f" · sha256 `{dec['sha256'][:16]}…`" if dec.get("sha256") else "")
                + (f"  \n> {dec['comment']}" if dec.get("comment") else ""))
elif res["status"] == "PASS":
    st.caption("Approve = you checked the diff, the simulation and the timing chart, and this exact code "
               "(identified by its hash) may later be deployed. Any change to the code needs a new run.")
    structure = res.get("risk") == "structure"
    reviewed = st.checkbox("I reviewed the changed states and transitions (state structure changed)") \
        if structure else True
    comment = st.text_input("Comment (optional for approve, required for reject)")
    c1, c2 = st.columns(2)
    try:
        if c1.button("✅ Approve this program", type="primary"):
            approve(res, reviewed_structure=reviewed,
                    path_confirmed=res.get("path") == settings.simulation.expected_path, comment=comment)
            st.rerun()
        if c2.button("⛔ Reject"):
            reject(res, comment)
            st.rerun()
    except ApprovalError as e:
        st.error(str(e))
else:
    st.caption("Only a run that passed can be approved.")

# ------------------------------------------------------------------ follow-up
if res["status"] == "PASS" and res.get("final_code") and not (dec and dec["decision"] == "REJECTED"):
    with st.expander("💬 Refine this result (follow-up request)"):
        st.caption("The AI starts from THIS generated program instead of the current PLC_PRG. "
                   "Checks and risk are still measured against the current PLC_PRG.")
        follow = st.text_area("What should change on top of this result?", key="follow", disabled=busy)
        if st.button("Run follow-up", disabled=busy):
            if not follow.strip():
                st.warning("Type the follow-up first.")
            else:
                full = f"{res['request']}\nFollow-up: {follow.strip()}"
                start_job(full, ai=ai, eng=settings.engineering, simcfg=settings.simulation,
                          # an unconfirmed AI path is NOT passed on as if a person had typed it
                          path=None if res.get("path_needs_confirm") else res.get("path"), base_code=Path(res["final_code"]).read_text(encoding="utf-8"),
                          follow_up_of=Path(res["run_dir"]).name)
                st.rerun()

st.divider()
st.caption("To put an approved program on the real machine, use the **🚀 Deploy to Pi** page "
           "(dry run first; a real deploy needs you to type 'yes').")
