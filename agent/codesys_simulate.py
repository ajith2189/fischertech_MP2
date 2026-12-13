# -*- coding: utf-8 -*-
# codesys_simulate.py - stage 4: run PLC_PRG in the CODESYS simulation and check one cycle
#
# Runs INSIDE CODESYS (CODESYS Scripting). It:
#   1. opens the SIM project and puts agent\work\PLC_PRG.st into PLC_PRG (like stage 3)
#   2. switches the device to simulation mode and CHECKS that it is on
#      (safety: if not, it stops - it must never log in to the real Pi)
#   3. builds; stops if there are compile errors
#   4. logs in to the simulation, starts, pulses PLC_PRG.bStart, waits for state 20
#   5. pulses SIM_MACHINE.bPlacePiece (one fake piece) and polls PLC_PRG.iState
#   6. checks: the states come in the EXPECTED order, back to 20, never 900, within TIMEOUT_S
#   7. stops, logs out, closes WITHOUT saving
#   8. writes agent\work\sim_result.txt  (first line: SIM=PASS or SIM=FAIL)
#
# Start (CODESYS must be closed):
#   Start-Process -Wait -FilePath "C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe" `
#     -ArgumentList '--profile="CODESYS V3.5 SP22 Patch 4"', '--noUI', `
#                   '--runscript="C:\Users\ajith\UNI\Project_automation\agent\codesys_simulate.py"'

from __future__ import print_function
import io
import re
import time

import json
import os

WORK = r"C:\Users\ajith\UNI\Project_automation\agent\work"
PROJECT = r"C:\Users\ajith\UNI\Project_automation\source_code\Fischertechnik_SIM.project"
CODE_FILE = os.path.join(WORK, "PLC_PRG.st")
RESULT_FILE = os.path.join(WORK, "sim_result.txt")
# the orchestrator writes work\job.json with the SIM project from Engineering settings
JOB = {}
if os.path.exists(os.path.join(WORK, "job.json")):
    with io.open(os.path.join(WORK, "job.json"), "r", encoding="utf-8") as jf:
        JOB = json.load(jf)
PROJECT = JOB.get("sim_project", PROJECT)

# expected states for one piece, starting when the piece is placed (machine waits in 20)
EXPECTED = [20, 30, 35, 40, 50, 60, 65, 70, 90, 95, 96, 97, 100, 110, 20]
FAULT_STATE = 900
TIMEOUT_S = 60.0        # max time for the whole cycle after the piece is placed
START_TIMEOUT_S = 15.0  # max time from bStart until the machine waits in state 20
POLL_S = 0.05           # read iState every 50 ms (every state lasts >= ~0.5 s)

lines = []
result = "FAIL"
reason = "script did not finish"


def log(text):
    print(text)
    lines.append(u"%s" % text)


def split_code(text):
    """Return (declaration, implementation), split after the last END_VAR line."""
    text = text.replace("\r\n", "\n")
    matches = list(re.finditer(r"^\s*END_VAR\s*$", text, re.M))
    if not matches:
        raise ValueError("no END_VAR found in " + CODE_FILE)
    cut = matches[-1].end()
    return text[:cut].strip() + "\n", text[cut:].strip() + "\n"


def find_device(proj):
    """Return the first device object (the PLC) in the project."""
    for obj in proj.get_children(True):
        if getattr(obj, "is_device", False):
            return obj
    raise ValueError("no device found in project")


def read_int(onlineapp, expr):
    """Read an INT variable. CODESYS returns text like 'INT#20'."""
    text = "%s" % onlineapp.read_value(expr)
    m = re.search(r"(-?\d+)\s*$", text)
    if not m:
        raise ValueError("cannot read a number from %s = %r" % (expr, text))
    return int(m.group(1))


def pulse(onlineapp, expr):
    """Write TRUE to a BOOL; the PLC program clears it again by itself."""
    onlineapp.set_prepared_value(expr, "TRUE")
    onlineapp.write_prepared_values()


def check_path(seen):
    """Compare the states seen with EXPECTED. Returns (ok, reason, missed)."""
    pos = 0
    missed = []
    for state in seen:
        if state == FAULT_STATE:
            return False, "reached FAULT state 900", missed
        # find this state in EXPECTED at or after the current position
        try:
            idx = EXPECTED.index(state, pos)
        except ValueError:
            return False, "unexpected state %d after %s" % (state, seen[:seen.index(state)]), missed
        missed.extend(EXPECTED[pos:idx])
        pos = idx + 1
    if pos < len(EXPECTED):
        return False, "cycle not finished, still missing %s" % EXPECTED[pos:], missed
    return True, "full cycle", missed


proj = None
onlineapp = None
try:
    # ---------- 1. put the code into PLC_PRG ----------
    f = io.open(CODE_FILE, "r", encoding="utf-8")
    declaration, implementation = split_code(f.read())
    f.close()
    log("Read %s" % CODE_FILE)

    if "pi_test" in os.path.basename(PROJECT).lower():
        raise RuntimeError("refusing to simulate in the real Pi project: " + PROJECT)
    log("Project: " + PROJECT)
    proj = projects.open(PROJECT)
    found = proj.find("PLC_PRG", True)
    if not found:
        raise ValueError("PLC_PRG not found in project")
    found[0].textual_declaration.replace(declaration)
    found[0].textual_implementation.replace(implementation)
    log("PLC_PRG replaced.")

    # ---------- 2. SAFETY: simulation must be ON before any login ----------
    device = find_device(proj)
    device.set_simulation_mode(True)
    if not device.get_simulation_mode():
        raise RuntimeError("simulation mode is NOT on - refusing to log in")
    log("Simulation mode: ON (checked) on device '%s'" % device.get_name())

    # ---------- 3. build ----------
    app = proj.active_application
    app.build()
    errors = -1
    for category in system.get_message_categories():
        for msg in system.get_messages(category):
            m = re.search(r"Compile complete -- (\d+) errors", getattr(msg, "text", str(msg)))
            if m:
                errors = int(m.group(1))
    log("Build: %d errors" % errors)
    if errors != 0:
        raise RuntimeError("build has %d errors - not simulating" % errors)

    # ---------- 4. login, start, bStart ----------
    onlineapp = online.create_online_application(app)
    onlineapp.login(OnlineChangeOption.Try, True)
    onlineapp.start()
    log("Logged in and started. Application state: %s" % onlineapp.application_state)

    pulse(onlineapp, "PLC_PRG.bStart")
    log("Pulsed PLC_PRG.bStart")
    t0 = time.time()
    state = read_int(onlineapp, "PLC_PRG.iState")
    while state != 20:
        if state == FAULT_STATE:
            raise RuntimeError("FAULT 900 before the piece was placed (iFaultState=%d)"
                               % read_int(onlineapp, "PLC_PRG.iFaultState"))
        if time.time() - t0 > START_TIMEOUT_S:
            raise RuntimeError("machine did not reach state 20 within %.0f s (iState=%d)"
                               % (START_TIMEOUT_S, state))
        time.sleep(POLL_S)
        state = read_int(onlineapp, "PLC_PRG.iState")
    log("Machine waits in state 20 after %.1f s" % (time.time() - t0))

    # ---------- 5. place one piece and watch iState ----------
    pulse(onlineapp, "SIM_MACHINE.bPlacePiece")
    log("Pulsed SIM_MACHINE.bPlacePiece")
    t0 = time.time()
    seen = [20]
    entered = [0.0]                       # time (s) when each seen state started
    finished = False
    while time.time() - t0 < TIMEOUT_S:
        state = read_int(onlineapp, "PLC_PRG.iState")
        if state != seen[-1]:
            seen.append(state)
            entered.append(time.time() - t0)
            if state == FAULT_STATE:
                break
            if state == 20:               # back to waiting: cycle is over
                finished = True
                break
        time.sleep(POLL_S)
    total = time.time() - t0

    # ---------- 6. report and check ----------
    log("States seen (state: entered at, lasted):")
    for i in range(len(seen)):
        lasted = (entered[i + 1] - entered[i]) if i + 1 < len(seen) else 0.0
        log("  %4d: %6.2f s  %5.2f s" % (seen[i], entered[i], lasted))

    ok, reason, missed = check_path(seen)
    if FAULT_STATE in seen:
        reason += " (iFaultState=%d)" % read_int(onlineapp, "PLC_PRG.iFaultState")
    if not finished and ok:
        ok, reason = False, "not back to 20 within %.0f s" % TIMEOUT_S
    if not finished and FAULT_STATE not in seen:
        reason += " - timeout after %.0f s, last state %d" % (TIMEOUT_S, seen[-1])
    if missed:
        # a state lasting less than one poll could be missed; the order is still correct
        log("WARNING: states not seen (too short to catch?): %s" % missed)
    log("Cycle time: %.1f s" % total)
    result = "PASS" if ok else "FAIL"

except Exception as e:
    reason = "SCRIPT FAILED: " + repr(e)
    log(reason)

finally:
    try:
        if onlineapp is not None and onlineapp.is_logged_in:
            onlineapp.stop()
            onlineapp.logout()
            log("Stopped and logged out.")
    except Exception as e:
        log("logout failed: " + repr(e))
    try:
        if proj is not None:
            proj.close()
            log("Project closed (not saved).")
    except Exception as e:
        log("close failed: " + repr(e))
    f = io.open(RESULT_FILE, "w", encoding="utf-8")
    f.write(u"SIM=%s\n" % result)
    f.write(u"REASON=%s\n" % reason)
    f.write(u"\n".join(lines) + u"\n")
    f.close()
