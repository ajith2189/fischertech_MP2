"""Deploy page: dry run, deploy an APPROVED program to the real Pi (typed 'yes'), verify, rollback."""

import time

import streamlit as st

from approvals import decision
from config import load_settings
from deploy import CONFIRM_WORD, DeployError, gates, rollback_points
from generate import RUNS_DIR
from jobs import current_job, start_job

settings, cfg_error = load_settings()
eng = settings.engineering
job = current_job()
busy = job is not None and job.running

st.title("🚀 Deploy to the Raspberry Pi")
st.error("**The real machine has moving sliders, belts and motors.** A deploy stops the PLC program while "
         "downloading, then starts it. After the 30 s start delay the machine homes (sliders move) and runs "
         "by itself. Make sure nobody has hands in the machine and the emergency stop is reachable.")
st.caption(f"Pi project: `{eng.pi_project}` (change on Engineering settings). CODESYS must be closed.")

approved = []
for d in sorted(RUNS_DIR.glob("*-orch"), reverse=True):
    dec = decision(d)
    if dec and dec.get("decision") == "APPROVED":
        approved.append((d, dec))

st.subheader("1. Choose an approved program")
if not approved:
    st.info("No approved program. Run a request on the Generate page, check it and press Approve.")
    run_dir = None
else:
    labels = {f"{d.name} – {dec['request'][:70]} (risk {dec.get('risk')}, sha256 {dec['sha256'][:12]}…)": d
              for d, dec in approved}
    run_dir = labels[st.selectbox("Approved program", list(labels), disabled=busy)]
    try:
        gates(run_dir, eng)
        st.success("All gates passed: approved, code hash matches, code checks pass, Pi project is not the SIM project.")
        ok = True
    except DeployError as e:
        st.error(f"Not deployable: {e}")
        ok = False

    st.subheader("2. Dry run (recommended first)")
    st.caption("Builds this code in the real Pi project, then closes it WITHOUT saving. No login, nothing "
               "reaches the Pi.")
    if st.button("Dry run", disabled=busy or not ok):
        if start_job(f"dry run {run_dir.name}", kind="dryrun", run_dir=run_dir, eng=eng):
            st.rerun()

    st.subheader("3. Deploy")
    st.caption("Saves the Pi project, logs in to the Pi (full download, program stopped meanwhile), starts it, "
               "creates the boot application, then watches up to 2 minutes READ-ONLY for one workpiece "
               "(back in 20, never 900). A backup of the Pi project and of its old PLC_PRG is kept for rollback.")
    typed = st.text_input(f"Type **{CONFIRM_WORD}** to download THIS program to the real Pi now",
                          key="deploy_yes", disabled=busy or not ok)
    if st.button("🚀 Deploy to Pi", type="primary", disabled=busy or not ok or typed != CONFIRM_WORD):
        if start_job(f"DEPLOY {run_dir.name}", kind="deploy", run_dir=run_dir, typed=typed, eng=eng):
            del st.session_state["deploy_yes"]          # every deploy needs a new 'yes'
            st.rerun()

st.subheader("4. Rollback")
points = rollback_points()
if not points:
    st.caption("No earlier deploy to roll back to.")
else:
    pt = {p["name"]: p for p in points}[st.selectbox("Put back the program that was on the Pi BEFORE deploy",
                                                     [p["name"] for p in points], disabled=busy)]
    with st.expander("Program that would be put back"):
        st.code(pt["code_file"].read_text(encoding="utf-8"), language="pascal")
    typed_rb = st.text_input(f"Type **{CONFIRM_WORD}** to roll back the real Pi now", key="rb_yes", disabled=busy)
    if st.button("↩ Roll back", disabled=busy or typed_rb != CONFIRM_WORD):
        if start_job(f"ROLLBACK to before {pt['name']}", kind="rollback", deploy_dir=pt["dir"], typed=typed_rb,
                     eng=eng):
            del st.session_state["rb_yes"]
            st.rerun()

# ------------------------------------------------------------------ job output
if job is not None and job.kind in ("dryrun", "deploy", "rollback"):
    st.divider()
    st.markdown(f"**{job.request}**")
    st.code("\n".join(job.log) or "starting …", language="text")
    if busy:
        st.write(f"⏳ Running … {time.time() - job.started:.0f} s")
        time.sleep(1)
        st.rerun()
    elif job.error:
        st.error(f"Stopped: {job.error}")
    elif job.result:
        r = job.result
        good = r["status"] in ("OK", "DRYRUN_OK")
        (st.success if good else st.error)(f"{r['status']} – {r['reason']}")
        if job.kind != "dryrun" and good:
            v = r["verify"]
            {"PASS": st.success, "NO_PIECE": st.warning}.get(v, st.error)(f"Verify (stage 6): {v}")
        with st.expander("Full result"):
            st.code(r["text"], language="text")
elif busy:
    st.info("Another job is running (Generate or Simulation page).")
