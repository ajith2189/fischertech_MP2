"""Code & machine page: current PLC_PRG (states, I/O), machine description, adopt an approved program."""

import difflib
from pathlib import Path

import streamlit as st

from approvals import ApprovalError, adopt, decision
from generate import MACHINE_FILE, PLC_FILE, RUNS_DIR
from machine_info import io_table, state_table

BACKUP_DIR = Path(__file__).resolve().parent.parent / "work" / "backup"

st.title("📄 Code & machine")
code = PLC_FILE.read_text(encoding="utf-8")
tab_states, tab_io, tab_code, tab_desc, tab_adopt = st.tabs(
    ["States", "Inputs / outputs", "PLC_PRG code", "Machine description (what the AI knows)", "Adopt approved program"])

with tab_states:
    st.caption(f"From `{PLC_FILE}` – the current, tested program.")
    st.dataframe(state_table(code), hide_index=True, width="stretch")

with tab_io:
    st.caption("Sections 1 (read inputs) and 6 (write outputs) – locked: the AI can never change them.")
    st.dataframe(io_table(code), hide_index=True, width="stretch")

with tab_code:
    st.code(code, language="pascal", line_numbers=True)

with tab_desc:
    st.caption(f"`{MACHINE_FILE}` is sent to the AI with every request. Keep it in sync with the program. "
               "It is in git, so earlier versions can be restored.")
    current_desc = MACHINE_FILE.read_text(encoding="utf-8")
    edited = st.text_area("Machine description (Markdown)", current_desc, height=400)
    if edited != current_desc:
        st.code("\n".join(difflib.unified_diff(current_desc.splitlines(), edited.splitlines(),
                                               "saved", "edited", lineterm="", n=1)), language="diff")
        if st.button("💾 Save machine description", type="primary"):
            tmp = MACHINE_FILE.with_suffix(".tmp")
            tmp.write_text(edited, encoding="utf-8")
            tmp.replace(MACHINE_FILE)
            st.success("Saved. Commit it in git when you are happy with it.")
    with st.expander("Preview"):
        st.markdown(edited)

with tab_adopt:
    st.caption("Make an APPROVED program the new current PLC_PRG (`source_code/src/PLC_PRG.st`). "
               "Its hash must still match the approval. The old file is backed up to `agent/work/backup/` "
               "(and stays in git). Future requests start from it. This does NOT deploy anything.")
    approved = []
    for d in sorted(RUNS_DIR.glob("*-orch"), reverse=True):
        dec = decision(d)
        if dec and dec.get("decision") == "APPROVED" and (d / "PLC_PRG_final.st").exists():
            approved.append((d, dec))
    if not approved:
        st.info("No approved program yet. Approve one on the Generate page.")
    else:
        labels = {f"{d.name} – {dec['request'][:60]} (risk {dec.get('risk')})": d for d, dec in approved}
        pick = st.selectbox("Approved program", list(labels))
        run_dir = labels[pick]
        new = (run_dir / "PLC_PRG_final.st").read_text(encoding="utf-8")
        diff = "\n".join(difflib.unified_diff(code.splitlines(), new.splitlines(), "current", "approved",
                                              lineterm="", n=2))
        st.code(diff or "(identical to the current program)", language="diff")
        sure = st.checkbox("I want this program to become the current PLC_PRG")
        if st.button("Adopt as current PLC_PRG", disabled=not sure or not diff):
            try:
                backup = adopt(run_dir, PLC_FILE, BACKUP_DIR)
                st.success(f"Adopted. Old version saved as {backup.name}. Commit `source_code/src/PLC_PRG.st` "
                           "in git, and update the machine description if the behaviour changed.")
            except ApprovalError as e:
                st.error(str(e))
