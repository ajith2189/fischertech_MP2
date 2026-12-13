# -*- coding: utf-8 -*-
# codesys_update_sim.py - put source_code\src\SIM_MACHINE.st into the SIM project and SAVE it.
#
# Runs INSIDE CODESYS. Only for the SIM project (refuses a project named *Pi_Test*).
# Builds first; saves ONLY if the build has 0 errors, otherwise closes without saving.
# Writes agent\work\update_sim_result.txt (first line: SAVED=YES or SAVED=NO).

from __future__ import print_function
import io
import os
import re

PROJECT = r"C:\Users\ajith\UNI\Project_automation\source_code\Fischertechnik_SIM.project"
SOURCE = r"C:\Users\ajith\UNI\Project_automation\source_code\src\SIM_MACHINE.st"
RESULT_FILE = r"C:\Users\ajith\UNI\Project_automation\agent\work\update_sim_result.txt"

lines = []
saved = False


def log(text):
    print(text)
    lines.append(u"%s" % text)


def panes(text):
    """Declaration = from 'PROGRAM SIM_MACHINE' to the last END_VAR before the BOTTOM PANE marker;
    implementation = everything after the BOTTOM PANE marker line."""
    text = text.replace("\r\n", "\n")
    bottom = re.search(r"^// ===== BOTTOM PANE.*$", text, re.M)
    start = re.search(r"^PROGRAM SIM_MACHINE\s*$", text, re.M)
    if not bottom or not start:
        raise ValueError("markers 'PROGRAM SIM_MACHINE' / '// ===== BOTTOM PANE' not found")
    top = text[start.start():bottom.start()]
    ends = list(re.finditer(r"^\s*END_VAR\s*$", top, re.M))
    return top[:ends[-1].end()].strip() + "\n", text[bottom.end():].strip() + "\n"


try:
    if "pi_test" in os.path.basename(PROJECT).lower():
        raise ValueError("refusing the real Pi project")
    f = io.open(SOURCE, "r", encoding="utf-8")
    decl, impl = panes(f.read())
    f.close()
    log("Read %s: %d declaration lines, %d code lines" % (SOURCE, decl.count("\n"), impl.count("\n")))

    proj = projects.open(PROJECT)
    found = proj.find("SIM_MACHINE", True)
    if not found:
        raise ValueError("SIM_MACHINE not found in the SIM project")
    found[0].textual_declaration.replace(decl)
    found[0].textual_implementation.replace(impl)
    log("SIM_MACHINE replaced.")

    proj.active_application.build()
    errors = -1
    for category in system.get_message_categories():
        for msg in system.get_messages(category):
            text = getattr(msg, "text", str(msg))
            log("MSG: " + text)
            m = re.search(r"Compile complete -- (\d+) errors", text)
            if m:
                errors = int(m.group(1))
    log("Build: %d errors" % errors)
    if errors == 0:
        proj.save()
        saved = True
        log("Project SAVED.")
    else:
        log("NOT saved (build errors).")
    proj.close()

except Exception as e:
    log("SCRIPT FAILED: " + repr(e))

finally:
    f = io.open(RESULT_FILE, "w", encoding="utf-8")
    f.write(u"SAVED=%s\n" % ("YES" if saved else "NO"))
    f.write(u"\n".join(lines) + u"\n")
    f.close()
