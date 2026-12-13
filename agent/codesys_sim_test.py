# -*- coding: utf-8 -*-
# codesys_sim_test.py - stage 4, step 1: can a script go online in SIMULATION?
#
# Runs INSIDE CODESYS (CODESYS Scripting). It:
#   1. opens the SIM project
#   2. switches the device to simulation mode and CHECKS that it really is on
#      (safety: if not, it stops here - it must never log in to the real Pi)
#   3. builds, logs in to the simulation (downloads), starts the application
#   4. reads PLC_PRG.iState 10 times (every 0.5 s)
#   5. stops, logs out, closes the project WITHOUT saving
#   6. writes agent\work\sim_test_result.txt
#
# No piece is placed, nothing is checked yet - this only tests the online steps.

from __future__ import print_function
import io
import time

PROJECT = r"C:\Users\ajith\UNI\Project_automation\source_code\Fischertechnik_SIM.project"
RESULT_FILE = r"C:\Users\ajith\UNI\Project_automation\agent\work\sim_test_result.txt"

lines = []


def log(text):
    print(text)
    lines.append(u"%s" % text)


def find_device(proj):
    """Return the first device object (the PLC) in the project."""
    for obj in proj.get_children(True):
        if getattr(obj, "is_device", False):
            return obj
    raise ValueError("no device found in project")


proj = None
onlineapp = None
try:
    proj = projects.open(PROJECT)
    log("Project opened.")

    device = find_device(proj)
    log("Device: " + device.get_name())

    # --- SAFETY: simulation must be ON before any login ---
    device.set_simulation_mode(True)
    if not device.get_simulation_mode():
        raise RuntimeError("simulation mode is NOT on - refusing to log in")
    log("Simulation mode: ON (checked)")

    app = proj.active_application
    app.build()
    log("Build done.")

    onlineapp = online.create_online_application(app)
    onlineapp.login(OnlineChangeOption.Try, True)   # True = delete other apps on the (simulated) PLC
    log("Logged in. Application state: %s" % onlineapp.application_state)

    onlineapp.start()
    log("Started. Application state: %s" % onlineapp.application_state)

    for i in range(10):
        value = onlineapp.read_value("PLC_PRG.iState")
        log("read %d: PLC_PRG.iState = %s" % (i, value))
        time.sleep(0.5)

except Exception as e:
    log("SCRIPT FAILED: " + repr(e))

finally:
    try:
        if onlineapp is not None:
            if onlineapp.is_logged_in:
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
    f.write(u"\n".join(lines) + u"\n")
    f.close()
