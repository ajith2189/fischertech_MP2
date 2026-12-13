"""
app.py - Streamlit GUI for the agent (stages 1-4).

Start (inside the venv, in the agent folder):
  streamlit run app.py --server.address localhost
'--server.address localhost' keeps the page on this laptop only (not on the Wi-Fi).

The agent runs in a background thread, so clicking around the page cannot
interrupt it while CODESYS is working. Only one run at a time (all runs share agent/work/).
"""

import difflib
import threading
import time
from pathlib import Path

import streamlit as st

from generate import PLC_FILE
from orchestrator import run

st.set_page_config(page_title="AIDA PLC agent", layout="wide")


class Job:
    """One agent run in a background thread."""

    def __init__(self, request: str):
        self.request = request
        self.log: list[str] = []
        self.result: dict | None = None
        self.error: str | None = None
        self.started = time.time()
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def _work(self) -> None:
        try:
            self.result = run(self.request, log=self.log.append)
        except Exception as e:          # show unexpected errors in the GUI instead of losing them
            self.error = repr(e)

    @property
    def running(self) -> bool:
        return self.thread.is_alive()


@st.cache_resource
def shared() -> dict:
    """One store for the whole Streamlit server: survives page reloads."""
    return {"job": None}


store = shared()
job: Job | None = store["job"]
busy = job is not None and job.running

# ------------------------------------------------------------------ input
st.title("AIDA – PLC agent")
st.caption("Generate → check → build → simulate (SIM project only). The real Pi is never touched here.")

request = st.text_area("What should the machine do differently?",
                       placeholder="e.g. make the drilling time 5 seconds", disabled=busy)
if st.button("Run", type="primary", disabled=busy):
    if not request.strip():
        st.warning("Type a request first.")
    elif store["job"] is not None and store["job"].running:     # another tab started one meanwhile
        st.warning("A run is already going.")
    else:
        store["job"] = Job(request.strip())
        st.rerun()

if job is None:
    st.info("Type a request and press Run. One run takes about 1.5–3 minutes per try (max 3 tries). "
            "CODESYS must be closed.")
    st.stop()

# ------------------------------------------------------------------ live log
st.subheader(f"Request: {job.request}")
if busy:
    st.write(f"⏳ Running … {time.time() - job.started:.0f} s")
st.code("\n".join(job.log) or "starting …", language="text")

if busy:
    time.sleep(1)
    st.rerun()                          # refresh the log every second while the agent works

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
    "failed at": t.get("stage_failed", "—" if t.get("sim") == "PASS" else ""),
    "build errors": t.get("build_errors", ""),
    "simulation": t.get("sim", ""),
    "reason": t.get("sim_reason", "") or "; ".join(t.get("text_checks", [])),
} for t in res["tries"]]
st.dataframe(rows, hide_index=True, width="stretch")

for t in res["tries"]:
    if t.get("explanation"):
        with st.expander(f"Try {t['try']}: what Gemini says it changed"):
            st.markdown(t["explanation"])

# code diff: current PLC_PRG -> code of the last try (the passing one if PASS)
last = Path(res["run_dir"]) / f"try{len(res['tries'])}" / "PLC_PRG.st"
if last.exists():
    old = PLC_FILE.read_text(encoding="utf-8").splitlines()
    new = last.read_text(encoding="utf-8").splitlines()
    diff = "\n".join(difflib.unified_diff(old, new, "PLC_PRG (current)", f"PLC_PRG (try {len(res['tries'])})",
                                          lineterm="", n=2))
    st.subheader("Code changes")
    st.code(diff or "(no changes)", language="diff")

# ------------------------------------------------------------------ deploy (stage 5, not built)
st.divider()
st.button("Deploy to Pi", disabled=True,
          help="Stage 5 is not built yet. When it is, it will need you to type 'yes' before anything goes to the Pi.")
st.caption("Deploy to Pi: stage 5, not built yet.")
