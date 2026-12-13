"""Engineering settings page: CODESYS, projects, checks, build warnings, safety rules."""

from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from checks import BANNED, LOCKED_SECTIONS
from config import EngineeringSettings, Settings, load_settings, save_settings

st.title("⚙ Engineering settings")
settings, cfg_error = load_settings()
if cfg_error:
    st.warning(cfg_error)
eng = settings.engineering


def path_status(p: str) -> str:
    return "✅ found" if Path(p).exists() else "❌ not found"


# ------------------------------------------------------------------ CODESYS
st.subheader("1. CODESYS")
exe = st.text_input("CODESYS.exe", eng.codesys_exe)
st.caption(path_status(exe))
profile = st.text_input("Profile", eng.codesys_profile)
timeout = st.number_input("Stop a CODESYS script after (s)", 30, 1800, eng.codesys_timeout_s, 10,
                          help="A hidden dialog in --noUI mode would otherwise hang forever")

# ------------------------------------------------------------------ projects
st.subheader("2. Projects")
sim = st.text_input("SIM project (build + simulation)", eng.sim_project)
st.caption(path_status(sim) + " · contains SIM_MACHINE · opened and closed **without saving**")
pi = st.text_input("Real Pi project (deploy, stage 5 – not built yet)", eng.pi_project)
st.caption(path_status(pi) + " · never used for build or simulation; the scripts refuse a project named *Pi_Test*")

# ------------------------------------------------------------------ checks
st.subheader("3. Code checks")
st.markdown("**Always on** (cannot be switched off):")
st.markdown(
    f"- sections {', '.join(map(str, LOCKED_SECTIONS))} unchanged · starts with `PROGRAM PLC_PRG`, no `END_PROGRAM`\n"
    "- `GVL_IO` written only in section 6 · input variables written only in section 1\n"
    "- unique state numbers · state 900 never leaves by itself · watchdog present · "
    "`bStop`/`bManual` clear `bAuto` · boot delay `tBoot` kept\n"
    "- banned: " + ", ".join(sorted(set(BANNED.values()))))
c1, c2 = st.columns(2)
exits = c1.checkbox("Every state needs a way out (`iState :=`)", eng.check_state_exits)
unreach = c2.checkbox("Warn about unreachable states", eng.warn_unreachable)

# ------------------------------------------------------------------ build warnings
st.subheader("4. Compiler warnings")
known = st.text_area("Known warnings (one text per line; these existed before the agent)",
                     "\n".join(eng.known_warnings), height=180,
                     help="Any other compiler message after a 0-error build is reported as a NEW warning")
fail_new = st.checkbox("A NEW warning fails the try (sent back to the AI)", eng.new_warnings_fail)

# ------------------------------------------------------------------ info
st.subheader("5. Machine")
cycle = st.number_input("Task cycle time (ms) – information; set in the CODESYS task", 1, 1000, eng.task_cycle_ms)

# ------------------------------------------------------------------ save
st.divider()
try:
    new_eng = EngineeringSettings(codesys_exe=exe, codesys_profile=profile, sim_project=sim, pi_project=pi,
                                  codesys_timeout_s=timeout, check_state_exits=exits, warn_unreachable=unreach,
                                  known_warnings=[k for k in known.splitlines() if k.strip()],
                                  new_warnings_fail=fail_new, task_cycle_ms=cycle)
    valid = True
except ValidationError as e:
    new_eng, valid = None, False
    st.error("Invalid settings: " + "; ".join(err["msg"] for err in e.errors()))

c1, c2 = st.columns(2)
if c1.button("💾 Save engineering settings", type="primary", disabled=not valid):
    save_settings(settings.model_copy(update={"engineering": new_eng}))
    st.success("Saved to agent/config.json.")
if c2.button("Reset engineering settings to defaults"):
    save_settings(settings.model_copy(update={"engineering": EngineeringSettings()}))
    st.rerun()

with st.expander("Safety rules that no setting can change"):
    st.markdown(
        "- Nothing is ever downloaded to the real Pi without a person typing **yes** at that moment.\n"
        "- `SIM_MACHINE` or code writing `GVL_IO` inputs never goes into the Pi project.\n"
        "- The AI can never unlock sections 1, 3, 5, 6, the device tree, PROFINET, I/O mapping or `GVL_IO`.\n"
        "- AI-generated logic is **non-safety logic**. Emergency stop and guards must stay hard-wired / "
        "safety-rated (ISO 13849 / IEC 62061).\n"
        "- The agent app and Ollama never run on the PLC Pi (real-time jitter, see docs/RESEARCH.md).")
