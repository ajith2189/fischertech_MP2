# -*- coding: utf-8 -*-
# codesys_simulate.py - stage 4: run PLC_PRG in the CODESYS simulation and run test scenarios
#
# Runs INSIDE CODESYS (CODESYS Scripting, Python 2.7 style). It:
#   1. opens the SIM project (from work\job.json) and puts work\PLC_PRG.st into PLC_PRG
#   2. switches the device to simulation mode and CHECKS that it is on
#      (safety: if not, it stops - it must never log in to the real Pi)
#   3. builds; stops if there are compile errors
#   4. logs in to the simulation and starts
#   5. runs every scenario from job.json (default: one normal piece). Between scenarios
#      it resets PLC_PRG (bStop/bStart) and SIM_MACHINE (bReset).
#      Results come from SIM_MACHINE's PER-SCAN trace (every state/output change) and
#      its safety-violation counters - not from polling.
#   6. stops, logs out, closes WITHOUT saving
#   7. writes work\sim_result.txt (first line SIM=PASS/FAIL, second REASON=...) and
#      work\sim_result.json (details for the GUI)

from __future__ import print_function, division
import io
import json
import os
import re
import time

WORK = r"C:\Users\ajith\UNI\Project_automation\agent\work"
PROJECT = r"C:\Users\ajith\UNI\Project_automation\source_code\Fischertechnik_SIM.project"
CODE_FILE = os.path.join(WORK, "PLC_PRG.st")
RESULT_FILE = os.path.join(WORK, "sim_result.txt")
RESULT_JSON = os.path.join(WORK, "sim_result.json")
DEFAULT_PATH = [20, 30, 35, 40, 50, 60, 65, 70, 90, 95, 96, 97, 100, 110, 20]

JOB = {}
if os.path.exists(os.path.join(WORK, "job.json")):
    with io.open(os.path.join(WORK, "job.json"), "r", encoding="utf-8") as jf:
        JOB = json.load(jf)
PROJECT = JOB.get("sim_project", PROJECT)
PATH = JOB.get("expected_path") or DEFAULT_PATH
SCENARIOS = JOB.get("scenarios") or [{"name": "normal_1_piece", "expect": "cycle", "pieces": 1, "timeout_s": 60}]

FAULT_STATE = 900
POLL_S = 0.05
START_TIMEOUT_S = 20.0

lines = []
details = []
result = "FAIL"
reason = "script did not finish"
onlineapp = None


def log(text):
    print(text)
    lines.append(u"%s" % text)


def split_code(text):
    text = text.replace("\r\n", "\n")
    matches = list(re.finditer(r"^\s*END_VAR\s*$", text, re.M))
    if not matches:
        raise ValueError("no END_VAR found in " + CODE_FILE)
    cut = matches[-1].end()
    return text[:cut].strip() + "\n", text[cut:].strip() + "\n"


def find_device(proj):
    for obj in proj.get_children(True):
        if getattr(obj, "is_device", False):
            return obj
    raise ValueError("no device found in project")


def read_num(expr):
    """INT/UDINT/WORD values come back as text like 'INT#20' or 'WORD#16#0F00'."""
    text = "%s" % onlineapp.read_value(expr)
    m = re.search(r"16#([0-9A-Fa-f_]+)\s*$", text)
    if m:
        return int(m.group(1).replace("_", ""), 16)
    m = re.search(r"(-?\d+)\s*$", text)
    if not m:
        raise ValueError("cannot read a number from %s = %r" % (expr, text))
    return int(m.group(1))


def read_bool(expr):
    return "TRUE" in ("%s" % onlineapp.read_value(expr)).upper()


def write(values):
    """values: list of (expression, text value). Written in one go."""
    for expr, value in values:
        onlineapp.set_prepared_value(expr, value)
    onlineapp.write_prepared_values()


def pulse(expr):
    write([(expr, "TRUE")])     # the PLC program clears it again by itself


def wait_state(target, timeout_s):
    t0 = time.time()
    s = read_num("PLC_PRG.iState")
    while s != target:
        if time.time() - t0 > timeout_s:
            raise RuntimeError("machine did not reach state %d within %.0f s (iState=%d)" % (target, timeout_s, s))
        time.sleep(POLL_S)
        s = read_num("PLC_PRG.iState")


def reset_machine():
    """Idle, no piece, no stuck input, homed, waiting in 20, empty trace."""
    pulse("PLC_PRG.bStop")
    time.sleep(0.3)
    write([("SIM_MACHINE.iStuckInput", "0"), ("SIM_MACHINE.bReset", "TRUE")])
    time.sleep(0.3)
    pulse("PLC_PRG.bStart")
    wait_state(20, START_TIMEOUT_S)
    time.sleep(0.3)
    pulse("SIM_MACHINE.bReset")          # clear the homing part of the trace
    time.sleep(0.2)


def read_trace():
    n = read_num("SIM_MACHINE.iTrCount")
    entries = []
    for i in range(n):
        entries.append((read_num("SIM_MACHINE.aTrState[%d]" % i),
                        read_num("SIM_MACHINE.aTrMs[%d]" % i),
                        read_num("SIM_MACHINE.aTrOut[%d]" % i)))
    viol = {"both_directions": read_num("SIM_MACHINE.udiViolBothDir"),
            "into_end_switch": read_num("SIM_MACHINE.udiViolEndSwitch"),
            "outputs_in_fault": read_num("SIM_MACHINE.udiViolFaultOut")}
    return entries, viol, read_bool("SIM_MACHINE.bTrOverflow"), read_num("SIM_MACHINE.iFirstViolState")


def states_of(entries):
    """Collapse the trace to state changes: [(state, entered_ms)]."""
    seq = []
    for s, ms, out in entries:
        if not seq or seq[-1][0] != s:
            seq.append((s, ms))
    return seq


def table(entries):
    seq = states_of(entries)
    if not seq:
        return []
    t0 = seq[0][1]
    rows = []
    for i, (s, ms) in enumerate(seq):
        lasted = (seq[i + 1][1] - ms) / 1000.0 if i + 1 < len(seq) else 0.0
        rows.append("  %4d: %6.2f s  %5.2f s" % (s, (ms - t0) / 1000.0, lasted))
    return rows


def evaluate(sc, entries, viol, overflow, first_viol, fault_state, stop_pulsed):
    seq = [s for s, _ in states_of(entries)]
    if sum(viol.values()) > 0:
        return False, "SAFETY VIOLATION %s (first one caused by a scan in state %d)" % (
            ", ".join("%s x%d" % (k, v) for k, v in sorted(viol.items()) if v), first_viol)
    if overflow:
        return False, "trace overflow (more than 400 changes) - outputs toggling?"
    expect = sc.get("expect", "cycle")
    if expect == "cycle":
        if FAULT_STATE in seq:
            return False, "reached FAULT 900 (iFaultState=%d) after %s" % (fault_state, seq[:seq.index(FAULT_STATE)])
        expected = list(PATH) + list(PATH[1:]) * (int(sc.get("pieces", 1)) - 1)
        for i, s in enumerate(expected):
            if i >= len(seq):
                return False, "cycle not finished within %ss, still missing %s" % (sc.get("timeout_s"), expected[i:])
            if seq[i] != s:
                return False, "after states %s expected %d but got %d" % (seq[:i], s, seq[i])
        if len(seq) > len(expected):
            return False, "extra states after the cycle: %s" % seq[len(expected):]
        return True, "full cycle x%d" % int(sc.get("pieces", 1))
    if expect == "stop":
        target = int(sc["stop_at_state"])
        if not stop_pulsed:
            return False, "state %d was never reached (seen %s)" % (target, seq)
        idx = [i for i, (s, ms, o) in enumerate(entries) if s == 0]
        if not idx:
            return False, "bStop did not bring the machine to state 0 (seen %s)" % seq
        after = entries[idx[0]:]
        if any(s != 0 for s, ms, o in after):
            return False, "after stop the machine left state 0 by itself: %s" % [s for s, ms, o in after]
        if any(o != 0 for s, ms, o in after):
            return False, "outputs still on in state 0 after stop (out=%04X)" % max(o for s, ms, o in after)
        return True, "stopped in state 0, outputs off, no restart"
    if expect == "fault":
        want = int(sc["fault_state"])
        if FAULT_STATE not in seq:
            return False, "expected FAULT 900 (iFaultState=%d) but it never faulted (seen %s)" % (want, seq)
        if fault_state != want:
            return False, "faulted, but iFaultState=%d instead of %d" % (fault_state, want)
        return True, "FAULT 900 with iFaultState=%d, outputs off" % want
    return False, "unknown scenario type %r" % expect


def run_scenario(sc):
    name = sc.get("name", "?")
    log("--- scenario %s (%s) ---" % (name, sc.get("expect", "cycle")))
    needed = {"stop": sc.get("stop_at_state"), "fault": sc.get("fault_state")}.get(sc.get("expect", "cycle"))
    if needed is not None and int(needed) not in PATH:
        why = "SKIPPED: state %d is not in the expected path (sequence changed)" % int(needed)
        log("  " + why)
        details.append({"name": name, "expect": sc.get("expect"), "ok": True, "skipped": True, "reason": why,
                        "seconds": 0, "violations": {}, "fault_state": 0, "trace": []})
        return True, why, []
    reset_machine()
    if int(sc.get("stuck_input", 0)):
        write([("SIM_MACHINE.bStuckValue", "TRUE" if sc.get("stuck_value", True) else "FALSE"),
               ("SIM_MACHINE.iStuckInput", str(int(sc["stuck_input"])))])
        log("  input I%d stuck at %s" % (int(sc["stuck_input"]), sc.get("stuck_value", True)))
    pulse("SIM_MACHINE.bPlacePiece")
    t0 = time.time()
    pieces, placed, cycles, seen110 = int(sc.get("pieces", 1)), 1, 0, False
    stop_pulsed, t_stop = False, None
    timeout = float(sc.get("timeout_s", 60))
    while time.time() - t0 < timeout:
        s = read_num("PLC_PRG.iState")
        if sc.get("expect") == "stop" and not stop_pulsed and s == int(sc["stop_at_state"]):
            pulse("PLC_PRG.bStop")
            stop_pulsed, t_stop = True, time.time()
            log("  bStop pulsed in state %d" % s)
        if stop_pulsed and time.time() - t_stop > 3.0:      # watch 3 s: no restart, outputs off
            break
        if s == FAULT_STATE:
            time.sleep(1.0)                                   # watch the outputs in FAULT
            break
        if sc.get("expect", "cycle") == "cycle":
            if s == 110:
                seen110 = True
            elif s == 20 and seen110:
                cycles, seen110 = cycles + 1, False
                if cycles >= pieces:
                    time.sleep(0.3)
                    break
                pulse("SIM_MACHINE.bPlacePiece")
                placed += 1
        time.sleep(POLL_S)
    duration = time.time() - t0
    entries, viol, overflow, first_viol = read_trace()
    fault_state = read_num("PLC_PRG.iFaultState")
    ok, why = evaluate(sc, entries, viol, overflow, first_viol, fault_state, stop_pulsed)
    log("  %s: %s (%.1f s, %d trace entries)" % ("PASS" if ok else "FAIL", why, duration, len(entries)))
    t_first = entries[0][1] if entries else 0
    details.append({"name": name, "expect": sc.get("expect", "cycle"), "ok": ok, "reason": why,
                    "seconds": round(duration, 1), "violations": viol, "fault_state": fault_state,
                    "trace": [[s, (ms - t_first) / 1000.0, o] for s, ms, o in entries]})
    return ok, why, table(entries)


proj = None
try:
    if "pi_test" in os.path.basename(PROJECT).lower():
        raise RuntimeError("refusing to simulate in the real Pi project: " + PROJECT)
    f = io.open(CODE_FILE, "r", encoding="utf-8")
    declaration, implementation = split_code(f.read())
    f.close()
    log("Project: " + PROJECT)
    proj = projects.open(PROJECT)
    found = proj.find("PLC_PRG", True)
    if not found:
        raise ValueError("PLC_PRG not found in project")
    found[0].textual_declaration.replace(declaration)
    found[0].textual_implementation.replace(implementation)

    # ---------- SAFETY: simulation must be ON before any login ----------
    device = find_device(proj)
    device.set_simulation_mode(True)
    if not device.get_simulation_mode():
        raise RuntimeError("simulation mode is NOT on - refusing to log in")
    log("Simulation mode: ON (checked) on device '%s'" % device.get_name())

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

    onlineapp = online.create_online_application(app)
    onlineapp.login(OnlineChangeOption.Try, True)
    onlineapp.start()
    log("Logged in and started. Expected path: %s" % PATH)

    results = []
    for sc in SCENARIOS:
        results.append((sc.get("name", "?"),) + run_scenario(sc))
    failed = [(n, why) for n, ok, why, rows in results if not ok]
    result = "FAIL" if failed else "PASS"
    skipped = len([1 for d in details if d.get("skipped")])
    reason = "; ".join("%s: %s" % f for f in failed) if failed else "all %d scenarios passed%s" % (
        len(results) - skipped, " (%d skipped)" % skipped if skipped else "")
    for n, ok, why, rows in results:
        lines.append(u"SCENARIO %s %s %s" % (n, "PASS" if ok else "FAIL", why))
        lines.extend(u"%s" % r for r in rows)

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
    f = io.open(RESULT_JSON, "w", encoding="utf-8")
    f.write(u"%s" % json.dumps({"result": result, "reason": reason, "expected_path": PATH,
                                 "scenarios": details}))
    f.close()
