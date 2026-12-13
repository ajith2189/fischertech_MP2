# -*- coding: utf-8 -*-
# codesys_deploy.py - stages 5 + 6: put an APPROVED PLC_PRG into the REAL Pi project, and (only in
# mode "deploy") download it to the Raspberry Pi, start it, create the boot application, then
# watch the machine read-only.
#
# Runs INSIDE CODESYS (Python 2.7 style). It is started ONLY by agent\deploy.py, which checks the
# approval hash and the person's typed "yes" first. This script checks again:
#   - the code file's sha256 must equal job["sha256"] (the approved code)
#   - the project must NOT contain SIM_MACHINE and its name must not contain "SIM"
#   - the code must not mention SIM_MACHINE
#   - mode "deploy": simulation mode must be OFF (it is never changed here)
# Mode "dry-run": open, replace, build, close WITHOUT saving. No login, nothing reaches the Pi.
# Writes work\deploy_result.txt (first line DEPLOY=OK|FAIL|DRYRUN_OK, then REASON=..., VERIFY=...).

from __future__ import print_function, division
import hashlib
import io
import json
import os
import re
import time

WORK = r"C:\Users\ajith\UNI\Project_automation\agent\work"
JOB_FILE = os.path.join(WORK, "deploy_job.json")
RESULT_FILE = os.path.join(WORK, "deploy_result.txt")
FAULT_STATE = 900

lines = []
status = "FAIL"
reason = "script did not finish"
verify = "NOT_RUN"
onlineapp = None
proj = None


def log(text):
    print(text)
    lines.append(u"%s" % text)


def split_code(text):
    text = text.replace("\r\n", "\n")
    m = list(re.finditer(r"^\s*END_VAR\s*$", text, re.M))
    if not m:
        raise ValueError("no END_VAR in code")
    return text[:m[-1].end()].strip() + "\n", text[m[-1].end():].strip() + "\n"


def find_device(p):
    for obj in p.get_children(True):
        if getattr(obj, "is_device", False):
            return obj
    raise ValueError("no device found in project")


def read_num(expr):
    text = "%s" % onlineapp.read_value(expr)
    m = re.search(r"(-?\d+)\s*$", text)
    if not m:
        raise ValueError("cannot read %s = %r" % (expr, text))
    return int(m.group(1))


def watch(seconds):
    """Stage 6, READ-ONLY: watch iState for one workpiece. Never writes a value."""
    t0 = time.time()
    seen, last, left20 = [], None, False
    while time.time() - t0 < seconds:
        s = read_num("PLC_PRG.iState")
        if s != last:
            seen.append(s)
            last = s
            log("  %6.1f s  iState = %d" % (time.time() - t0, s))
        if s == FAULT_STATE:
            return "FAIL", "FAULT 900 (iFaultState=%d) after %s" % (read_num("PLC_PRG.iFaultState"), seen)
        if s not in (0, 10, 20):
            left20 = True
        if left20 and s == 20:
            return "PASS", "one workpiece done, back in 20: %s" % seen
        time.sleep(0.1)
    if not left20:
        return "NO_PIECE", "no workpiece came within %d s (states seen %s) - place one and watch by hand" % (
            seconds, seen)
    return "FAIL", "cycle not finished within %d s: %s" % (seconds, seen)


try:
    with io.open(JOB_FILE, "r", encoding="utf-8") as jf:
        job = json.load(jf)
    mode = job["mode"]
    if mode not in ("dry-run", "deploy"):
        raise RuntimeError("unknown mode %r" % mode)
    project_path = job["pi_project"]
    if "sim" in os.path.basename(project_path).lower():
        raise RuntimeError("refusing: this looks like the SIM project: " + project_path)

    with io.open(job["code_file"], "r", encoding="utf-8") as f:
        code = f.read()
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    if digest != job["sha256"]:
        raise RuntimeError("code hash %s does not match the approved hash %s" % (digest[:16], job["sha256"][:16]))
    if "SIM_MACHINE" in code:
        raise RuntimeError("refusing: the code mentions SIM_MACHINE")
    declaration, implementation = split_code(code)
    log("Mode: %s. Code hash OK (%s...)." % (mode, digest[:16]))

    proj = projects.open(project_path)
    log("Project: " + project_path)
    if proj.find("SIM_MACHINE", True):
        raise RuntimeError("refusing: the project contains SIM_MACHINE - this is not the real Pi project")
    found = proj.find("PLC_PRG", True)
    if not found:
        raise ValueError("PLC_PRG not found")
    # backup of what is in the project now (for rollback)
    with io.open(job["backup_file"], "w", encoding="utf-8") as bf:
        bf.write(found[0].textual_declaration.text.rstrip() + u"\n\n\n" +
                 found[0].textual_implementation.text.rstrip() + u"\n")
    log("Backup of the old PLC_PRG: " + job["backup_file"])
    found[0].textual_declaration.replace(declaration)
    found[0].textual_implementation.replace(implementation)

    device = find_device(proj)
    sim_on = device.get_simulation_mode()
    log("Simulation mode in the Pi project: %s" % ("ON" if sim_on else "off"))

    app = proj.active_application
    app.build()
    errors = -1
    for category in system.get_message_categories():
        for msg in system.get_messages(category):
            text = getattr(msg, "text", str(msg))
            m = re.search(r"Compile complete -- (\d+) errors", text)
            if m:
                errors = int(m.group(1))
                log("MSG: " + text)
    log("Build: %d errors" % errors)
    if errors != 0:
        raise RuntimeError("build in the Pi project has %d errors - nothing downloaded" % errors)

    if mode == "dry-run":
        status, reason = "DRYRUN_OK", "builds in the Pi project with 0 errors; nothing downloaded, project not saved"
    else:
        if sim_on:
            raise RuntimeError("simulation mode is ON in the Pi project - refusing to deploy (switch it off by hand)")
        proj.save()                       # the project must match what is on the PLC
        log("Pi project saved.")
        onlineapp = online.create_online_application(app)
        onlineapp.login(OnlineChangeOption.Never, True)     # full download; the program is stopped meanwhile
        log("Logged in, downloaded.")
        onlineapp.start()
        log("Started.")
        onlineapp.create_boot_application()
        log("Boot application created.")
        status, reason = "OK", "downloaded, started, boot application created"
        verify, why = watch(int(job.get("verify_s", 120)))
        log("Verify: %s - %s" % (verify, why))

except Exception as e:
    reason = "FAILED: " + repr(e)
    log(reason)

finally:
    try:
        if onlineapp is not None and onlineapp.is_logged_in:
            onlineapp.logout()            # the PLC keeps running; only the connection ends
            log("Logged out (PLC keeps running).")
    except Exception as e:
        log("logout failed: " + repr(e))
    try:
        if proj is not None:
            proj.close()
            log("Project closed.")
    except Exception as e:
        log("close failed: " + repr(e))
    with io.open(RESULT_FILE, "w", encoding="utf-8") as f:
        f.write(u"DEPLOY=%s\nREASON=%s\nVERIFY=%s\n" % (status, reason, verify))
        f.write(u"\n".join(lines) + u"\n")
