"""Simulation & tests page: expected state path, test scenarios, run them on a program (no AI)."""

import time
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from config import Scenario, SimulationSettings, load_settings, save_settings
from generate import PLC_FILE
from jobs import current_job, start_job
from sim_view import show_sim_results

settings, cfg_error = load_settings()
simcfg = settings.simulation
job = current_job()
busy = job is not None and job.running

st.title("🧪 Simulation & tests")
st.caption("Runs in the CODESYS simulation of the SIM project only. The fake machine (SIM_MACHINE) records "
           "every PLC scan and counts safety violations.")
if cfg_error:
    st.warning(cfg_error)

# ------------------------------------------------------------------ expected path
st.subheader("1. Expected state path for one workpiece")
path_text = st.text_input("States in order (start and end with 20)", ", ".join(map(str, simcfg.expected_path)),
                          help="Used by every 'cycle' scenario. A request that adds or removes a state needs a "
                               "new path here (or on the Generate page for one run).")

# ------------------------------------------------------------------ scenarios
st.subheader("2. Test scenarios")
st.markdown("- **cycle**: pieces go through the expected path, never 900\n"
            "- **stop**: `bStop` is pulsed when *stop at state* is reached → state 0, all outputs off, no restart\n"
            "- **fault**: input *stuck input* (1–9 = I1–I9) is frozen at *stuck value* (light barrier: ✔ = beam "
            "free) → must end in 900 with `iFaultState` = *fault state*\n\n"
            "Safety is checked in **every** scenario on every scan: a slider never forward and backward together, "
            "never driven into a pressed end button, all outputs off in 900.")
table = st.data_editor(
    [s.model_dump() for s in simcfg.scenarios], num_rows="dynamic", width="stretch", key="scen",
    column_config={
        "name": st.column_config.TextColumn("name", required=True),
        "enabled": st.column_config.CheckboxColumn("on", default=True),
        "expect": st.column_config.SelectboxColumn("type", options=["cycle", "stop", "fault"], default="cycle",
                                                   required=True),
        "pieces": st.column_config.NumberColumn("pieces", min_value=1, max_value=5, default=1),
        "stop_at_state": st.column_config.NumberColumn("stop at state"),
        "stuck_input": st.column_config.NumberColumn("stuck input", min_value=0, max_value=9, default=0),
        "stuck_value": st.column_config.CheckboxColumn("stuck value", default=True),
        "fault_state": st.column_config.NumberColumn("fault state"),
        "timeout_s": st.column_config.NumberColumn("timeout s", min_value=5, max_value=600, default=60),
    })

try:
    path = [int(x) for x in path_text.replace(";", ",").split(",") if x.strip()]
    new_sim = SimulationSettings(
        expected_path=path, codesys_timeout_s=simcfg.codesys_timeout_s,
        scenarios=[Scenario(**{k: v for k, v in row.items() if v is not None and v == v}) for row in table])
    valid = True
except (ValueError, ValidationError) as e:
    new_sim, valid = None, False
    msgs = [err["msg"] for err in e.errors()] if isinstance(e, ValidationError) else [str(e)]
    st.error("Invalid: " + "; ".join(msgs))

c1, c2 = st.columns(2)
if c1.button("💾 Save path and scenarios", type="primary", disabled=not valid):
    save_settings(settings.model_copy(update={"simulation": new_sim}))
    st.success("Saved.")
if c2.button("Reset to defaults"):
    save_settings(settings.model_copy(update={"simulation": SimulationSettings()}))
    st.rerun()

# ------------------------------------------------------------------ run
st.subheader("3. Run the tests (no AI)")
sources = {"current PLC_PRG (source_code/src/PLC_PRG.st)": PLC_FILE}
if job is not None and job.kind == "run" and job.result and job.result.get("run_dir"):
    n = len(job.result.get("tries", []))
    last = Path(job.result["run_dir"]) / f"try{n}" / "PLC_PRG.st"
    if last.exists():
        sources[f"last generated program (try {n} of '{job.request[:40]}')"] = last
src = st.radio("Program to test", list(sources))
st.caption("Unsaved changes in the table above are used for this run. One run takes about 40 s per scenario. "
           "CODESYS must be closed.")
if st.button("▶ Run tests", disabled=busy or not valid):
    code = sources[src].read_text(encoding="utf-8")
    enabled = [s.name for s in new_sim.scenarios if s.enabled]
    if not enabled:
        st.warning("Switch on at least one scenario.")
    elif not start_job(f"tests ({', '.join(enabled)}) on {src.split(' (')[0]}", kind="simulate",
                       code=code, simcfg=new_sim):
        st.warning("A job is already running.")
    else:
        st.rerun()

if job is None or job.kind != "simulate":
    if busy:
        st.info("The Generate page is running a job; wait until it is finished.")
    st.stop()

st.markdown(f"**{job.request}**")
if busy:
    st.write(f"⏳ Running … {time.time() - job.started:.0f} s")
    st.code("\n".join(job.log) or "starting …", language="text")
    time.sleep(1)
    st.rerun()
if job.error:
    st.error(f"Crashed: {job.error}")
    st.stop()
res = job.result
st.markdown(f"### Result: {':green[PASS]' if res['pass'] else ':red[FAIL]'} – {res['reason']}")
show_sim_results(res.get("json"), key="simpage")
with st.expander("Full log"):
    st.code("\n".join(job.log), language="text")
