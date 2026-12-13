"""History page: all runs, one run in detail, and the audit log with its hash-chain check."""

import csv
import difflib
import io
import json
from pathlib import Path

import streamlit as st

import audit
from approvals import decision
from config import load_settings
from decision_view import show_decision, show_path_confirm, show_review
from generate import PLC_FILE, RUNS_DIR
from sim_view import show_sim_results

settings, _ = load_settings()
st.title("📜 History & audit")
tab_runs, tab_audit = st.tabs(["Runs", "Audit log"])


def load_runs() -> list[dict]:
    rows = []
    for d in sorted(RUNS_DIR.glob("*-orch"), reverse=True):
        f = d / "result.json"
        if not f.exists():
            continue
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        dec = decision(d) or {}
        rows.append({"run": d.name, "time": r.get("time", ""), "request": r.get("request", ""),
                     "status": r.get("status", ""), "tries": len(r.get("tries", [])), "s": r.get("seconds"),
                     "risk": r.get("risk") or "", "decision": dec.get("decision", ""),
                     "follow-up of": r.get("follow_up_of") or "", "_result": r})
    return rows


with tab_runs:
    runs = load_runs()
    c1, c2 = st.columns([1, 2])
    status = c1.multiselect("Status", ["PASS", "FAIL", "STOPPED"], default=["PASS", "FAIL", "STOPPED"])
    text = c2.text_input("Search in requests")
    shown = [r for r in runs if r["status"] in status and text.lower() in r["request"].lower()]
    st.caption(f"{len(shown)} of {len(runs)} runs · " +
               f"{sum(r['status'] == 'PASS' for r in runs)} passed · "
               f"{sum(r['decision'] == 'APPROVED' for r in runs)} approved")
    st.dataframe([{k: v for k, v in r.items() if not k.startswith("_")} for r in shown],
                 hide_index=True, width="stretch")
    if shown:
        pick = st.selectbox("Open run", [r["run"] for r in shown],
                            format_func=lambda n: f"{n} – {next(r['request'] for r in shown if r['run'] == n)[:70]}")
        r = next(x for x in shown if x["run"] == pick)
        res, run_dir = r["_result"], RUNS_DIR / pick
        st.markdown(f"**{res['status']}** – {res.get('reason', '')} · {res.get('seconds')} s · "
                    f"AI {res.get('ai', {}).get('provider')}/{res.get('ai', {}).get('model')}")
        res = {**res, "run_dir": str(run_dir)}       # the folder may have moved since the run
        if res.get("final_code"):
            res["final_code"] = str(run_dir / "PLC_PRG_final.st")
        n = len(res.get("tries", []))
        for t in res.get("tries", [])[-1:]:
            if t.get("explanation"):
                st.markdown("**What the AI says it changed:**\n\n" + t["explanation"])
        show_path_confirm(res, settings, f"hist_{pick}")
        show_review(res)
        st.markdown("**Decision**")
        show_decision(res, settings, f"hist_{pick}")
        last = run_dir / f"try{n}"
        sim_json = last / "sim_result.json"
        if sim_json.exists():
            with st.expander("Simulation (last try)"):
                show_sim_results(json.loads(sim_json.read_text(encoding="utf-8")), key=f"hist_{pick}")
        if (last / "PLC_PRG.st").exists():
            with st.expander("Code changes (last try vs. current PLC_PRG)"):
                diff = difflib.unified_diff(PLC_FILE.read_text(encoding="utf-8").splitlines(),
                                            (last / "PLC_PRG.st").read_text(encoding="utf-8").splitlines(),
                                            "current", f"try {n}", lineterm="", n=2)
                st.code("\n".join(diff) or "(no changes)", language="diff")
        if (run_dir / "log.txt").exists():
            with st.expander("Log"):
                st.code((run_dir / "log.txt").read_text(encoding="utf-8"), language="text")

with tab_audit:
    ok, msg = audit.verify()
    (st.success if ok else st.error)(f"Hash chain: {msg}")
    st.caption(f"`{audit.AUDIT_FILE}` – append-only; each line holds the hash of the line before it. "
               "Keys are never written here, only their names.")
    events = audit.read()
    kinds = sorted({e["event"] for e in events})
    sel = st.multiselect("Events", kinds, default=kinds)
    rows = [{"time": e.get("time"), "user": e.get("user"), "event": e["event"],
             "details": json.dumps({k: v for k, v in e.items() if k not in ("time", "user", "event", "prev")},
                                   ensure_ascii=False)[:300]}
            for e in reversed(events) if e["event"] in sel]
    st.dataframe(rows, hide_index=True, width="stretch")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["time", "user", "event", "details"])
    w.writeheader()
    w.writerows(rows)
    st.download_button("Download as CSV", buf.getvalue(), "audit.csv", "text/csv", disabled=not rows)
