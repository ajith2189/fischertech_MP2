"""decision_view.py - AI path confirmation, reviewer note and approve/reject, shared by Generate and History."""

import streamlit as st

from approvals import ApprovalError, approve, decision, reject
from config import Settings, save_settings


def show_path_confirm(res: dict, settings: Settings, key: str) -> None:
    if not res.get("path_needs_confirm"):
        return
    saved = settings.simulation.expected_path
    st.warning("The simulation passed with an expected path **proposed by the AI**. Check that this is what "
               "one workpiece should really do before you trust the result.\n\n"
               f"- saved path: `{', '.join(map(str, saved))}`\n- AI path: `{', '.join(map(str, res['path']))}`")
    if res["path"] == saved:
        st.success("Confirmed – this is now the saved expected path.")
    elif st.button("✅ Confirm: save the AI path as the expected path", key=f"{key}_confirm"):
        save_settings(settings.model_copy(update={"simulation": settings.simulation.model_copy(
            update={"expected_path": res["path"]})}))
        st.rerun()


def show_review(res: dict) -> None:
    if res.get("review"):
        rv = res["review"]
        text = f"**Reviewer ({rv.get('model', '')}, advice only): {rv['verdict']}**\n\n" + \
               "\n".join(f"- {n}" for n in rv["notes"])
        (st.success if rv["verdict"] == "ok" else st.warning)(text)


def show_decision(res: dict, settings: Settings, key: str) -> dict | None:
    """Shows the decision, or the approve/reject controls for a PASS run. Returns the decision."""
    dec = decision(res["run_dir"])
    if dec:
        icon = "✅" if dec["decision"] == "APPROVED" else "⛔"
        st.markdown(f"{icon} **{dec['decision']}** by {dec['user']} at {dec['time']}"
                    + (f" · sha256 `{dec['sha256'][:16]}…`" if dec.get("sha256") else "")
                    + (f"  \n> {dec['comment']}" if dec.get("comment") else ""))
        return dec
    if res.get("status") != "PASS":
        st.caption("Only a run that passed can be approved.")
        return None
    st.caption("Approve = you checked the diff, the simulation and the timing chart, and this exact code "
               "(identified by its hash) may later be deployed. Any change to the code needs a new run.")
    reviewed = st.checkbox("I reviewed the changed states and transitions (state structure changed)",
                           key=f"{key}_reviewed") if res.get("risk") == "structure" else True
    comment = st.text_input("Comment (optional for approve, required for reject)", key=f"{key}_comment")
    c1, c2 = st.columns(2)
    try:
        if c1.button("✅ Approve this program", type="primary", key=f"{key}_approve"):
            approve(res, reviewed_structure=reviewed,
                    path_confirmed=res.get("path") == settings.simulation.expected_path, comment=comment)
            st.rerun()
        if c2.button("⛔ Reject", key=f"{key}_reject"):
            reject(res, comment)
            st.rerun()
    except ApprovalError as e:
        st.error(str(e))
    return None
