# -*- coding: utf-8 -*-
# codesys_build_test.py - stage 3, test 1
#
# This script runs INSIDE CODESYS (CODESYS Scripting), not in your venv.
# It opens the SIM project, builds it, writes all compiler messages to a
# log file and closes the project WITHOUT saving. It changes nothing.
#
# Start it from PowerShell (CODESYS must be closed first):
#   Start-Process -Wait -FilePath "C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe" `
#     -ArgumentList '--profile="CODESYS V3.5 SP22 Patch 4"', '--noUI', `
#                   '--runscript="C:\Users\ajith\UNI\Project_automation\agent\codesys_build_test.py"'
#
# 'projects' and 'system' are provided by CODESYS itself, no import needed.
# Written for the Python 2.7 style that CODESYS scripting uses (works in 3 too).

from __future__ import print_function

PROJECT = r"C:\Users\ajith\UNI\Project_automation\source_code\Fischertechnik_SIM.project"
LOGFILE = r"C:\Users\ajith\UNI\Project_automation\agent\codesys_build_log.txt"

lines = []


def log(text):
    print(text)
    lines.append(text)


try:
    log("Opening: " + PROJECT)
    proj = projects.open(PROJECT)

    app = proj.active_application
    log("Application: " + app.get_name())

    log("Building ...")
    app.build()

    errors = 0
    warnings = 0
    for category in system.get_message_categories():
        for msg in system.get_messages(category):
            severity = str(getattr(msg, "severity", "?"))
            text = getattr(msg, "text", str(msg))
            log("[" + severity + "] " + text)
            if "error" in severity.lower():
                errors += 1
            elif "warning" in severity.lower():
                warnings += 1

    log("RESULT: %d errors, %d warnings" % (errors, warnings))
    proj.close()
    log("Project closed (not saved).")

except Exception as e:
    log("SCRIPT FAILED: " + repr(e))

finally:
    f = open(LOGFILE, "w")
    f.write("\n".join(lines) + "\n")
    f.close()
