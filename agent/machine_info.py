"""machine_info.py - readable tables from PLC_PRG: states (with transitions and outputs) and the I/O map."""

import re

import checks


def state_table(code: str) -> list[dict]:
    """One row per CASE state: number, comment, next states, outputs switched on."""
    impl = checks.split_decl(code)[1]
    m = re.search(r"CASE\s+iState\s+OF(.*)END_CASE", impl, re.S | re.I)
    if not m:
        return []
    body = m.group(1)
    for e in reversed(list(re.finditer(r"^\s*ELSE\s*$", body, re.M))):     # cut the CASE-level ELSE
        if not re.search(r"\bEND_IF\b", body[e.end():]):
            body = body[:e.start()]
            break
    labels = list(re.finditer(r"^\s*(\d+)\s*:(?!=)([^\n]*)", body, re.M))
    rows = []
    for i, lab in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(body)
        part = checks.strip_comments(body[lab.end():end])
        comment = lab.group(2).split("//", 1)[1].strip() if "//" in lab.group(2) else ""
        nxt = list(dict.fromkeys(re.findall(r"iState\s*:=\s*(\d+)", part)))
        outs = list(dict.fromkeys(re.findall(r"\b(q\w+)\s*:=\s*(?!FALSE)", part)))
        rows.append({"state": int(lab.group(1)), "what": comment, "goes to": ", ".join(nxt) or "—",
                     "outputs on": ", ".join(outs) or "—"})
    return rows


def io_table(code: str) -> list[dict]:
    """Inputs from section 1 and outputs from section 6 with their GVL_IO address and comment."""
    rows = []
    for line in checks.section_raw(code, 1).splitlines():
        m = re.match(r"\s*(\w+)\s*:=\s*(GVL_IO\.\w+\.\d+)[^/]*(?://\s*(.*))?", line)
        if m:
            rows.append({"direction": "input", "variable": m.group(1), "address": m.group(2),
                         "meaning": (m.group(3) or "").strip()})
    for line in checks.section_raw(code, 6).splitlines():
        m = re.match(r"\s*(GVL_IO\.\w+\.\d+)\s*:=\s*(\w+)\s*;(?:\s*//\s*(.*))?", line)
        if m:
            rows.append({"direction": "output", "variable": m.group(2), "address": m.group(1),
                         "meaning": (m.group(3) or "").strip()})
    return rows
