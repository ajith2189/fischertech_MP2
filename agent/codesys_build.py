# -*- coding: utf-8 -*-
# codesys_build.py - stage 3: put new code into PLC_PRG and build
#
# Runs INSIDE CODESYS (CODESYS Scripting). It:
#   1. opens the SIM project
#   2. reads agent\work\PLC_PRG.st and splits it into declaration and code
#      (declaration = everything up to and including the LAST 'END_VAR' line)
#   3. replaces the declaration and code of PLC_PRG
#   4. builds
#   5. writes agent\work\build_result.txt (first line: ERRORS=<n>)
#   6. closes the project WITHOUT saving (your project file stays unchanged)
#
# Start (CODESYS must be closed):
#   Start-Process -Wait -FilePath "C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe" `
#     -ArgumentList '--profile="CODESYS V3.5 SP22 Patch 4"', '--noUI', `
#                   '--runscript="C:\Users\ajith\UNI\Project_automation\agent\codesys_build.py"'

from __future__ import print_function
import re
import io

import json
import os

WORK = r"C:\Users\ajith\UNI\Project_automation\agent\work"
PROJECT = r"C:\Users\ajith\UNI\Project_automation\source_code\Fischertechnik_SIM.project"
CODE_FILE = os.path.join(WORK, "PLC_PRG.st")
RESULT_FILE = os.path.join(WORK, "build_result.txt")
# the orchestrator writes work\job.json with the SIM project from Engineering settings
if os.path.exists(os.path.join(WORK, "job.json")):
    with io.open(os.path.join(WORK, "job.json"), "r", encoding="utf-8") as jf:
        PROJECT = json.load(jf).get("sim_project", PROJECT)

lines = []
compile_errors = -1          # -1 = unknown (script failed before the build finished)


def log(text):
    print(text)
    lines.append(text)


def split_code(text):
    """Return (declaration, implementation), split after the last END_VAR line."""
    text = text.replace("\r\n", "\n")
    matches = list(re.finditer(r"^\s*END_VAR\s*$", text, re.M))
    if not matches:
        raise ValueError("no END_VAR found in " + CODE_FILE)
    cut = matches[-1].end()
    return text[:cut].strip() + "\n", text[cut:].strip() + "\n"


try:
    f = io.open(CODE_FILE, "r", encoding="utf-8")
    code = f.read()
    f.close()
    declaration, implementation = split_code(code)
    log("Read %s: %d declaration lines, %d code lines"
        % (CODE_FILE, declaration.count("\n"), implementation.count("\n")))

    if "pi_test" in os.path.basename(PROJECT).lower():
        raise ValueError("refusing to touch the real Pi project: " + PROJECT)
    log("Project: " + PROJECT)
    proj = projects.open(PROJECT)
    found = proj.find("PLC_PRG", True)
    if not found:
        raise ValueError("PLC_PRG not found in project")
    pou = found[0]

    pou.textual_declaration.replace(declaration)
    pou.textual_implementation.replace(implementation)
    log("PLC_PRG replaced.")

    app = proj.active_application
    app.build()

    for category in system.get_message_categories():
        for msg in system.get_messages(category):
            text = getattr(msg, "text", str(msg))
            log("MSG: " + text)
            # the build summary line looks like: 'Compile complete -- 0 errors, 0 warnings'
            m = re.search(r"Compile complete -- (\d+) errors", text)
            if m:
                compile_errors = int(m.group(1))

    proj.close()
    log("Project closed (not saved).")

except Exception as e:
    log("SCRIPT FAILED: " + repr(e))

finally:
    f = io.open(RESULT_FILE, "w", encoding="utf-8")
    f.write(u"ERRORS=%d\n" % compile_errors)
    f.write(u"\n".join([u"%s" % l for l in lines]) + u"\n")
    f.close()
