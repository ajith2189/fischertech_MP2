"""
checks.py - deterministic checks on generated PLC_PRG code (no AI, no CODESYS).

ERROR findings stop the try (sent back to the AI). WARNING findings are shown only.
Core checks are always on; a few optional ones can be switched off in Engineering settings.
Also computes the risk level of a change (constants / logic / structure).
"""

import re
from dataclasses import dataclass

ERROR, WARNING = "error", "warning"
LOCKED_SECTIONS = (1, 3, 5, 6)          # never changeable (CLAUDE.md rule 3)

# constructs that have no place in generated sequence logic (memory, files, network, OS)
BANNED = {
    r"\bPOINTER\s+TO\b": "pointers (POINTER TO)",
    r"\bREFERENCE\s+TO\b": "references (REFERENCE TO)",
    r"\bADR\s*\(": "ADR() (memory addresses)",
    r"\b__NEW\b|\b__DELETE\b": "dynamic memory (__NEW/__DELETE)",
    r"\bSys(Mem|File|Sock|Process|Com|Dir|Shm)\w*": "system libraries (SysMem/SysFile/SysSock/...)",
    r"\bVAR_GLOBAL\b": "new global variables (VAR_GLOBAL)",
    r"\bVAR_(IN_)?OUT\b|\bVAR_INPUT\b": "program interface changes (VAR_INPUT/VAR_OUTPUT)",
    r"\b(WHILE|REPEAT)\b": "WHILE/REPEAT loops (never wait in a loop; wait by staying in a state)",
    r"\bJMP\b": "JMP",
}


@dataclass
class Finding:
    severity: str
    rule: str
    message: str

    def __str__(self) -> str:
        return f"[{self.severity}] {self.rule}: {self.message}"


# ---------------------------------------------------------------- helpers

def strip_comments(code: str) -> str:
    code = re.sub(r"\(\*.*?\*\)", " ", code, flags=re.S)
    return re.sub(r"//[^\n]*", "", code)


def split_decl(code: str) -> tuple[str, str]:
    """(declaration, implementation), split after the last END_VAR."""
    matches = list(re.finditer(r"^\s*END_VAR\s*$", code, re.M))
    if not matches:
        return "", code
    return code[:matches[-1].end()], code[matches[-1].end():]


def section_raw(code: str, n: int) -> str:
    m = re.search(rf"// -+ {n}\..*?(?=// -+ \d+\.|\Z)", code, re.S)
    return m.group(0) if m else ""


def section_norm(code: str, n: int) -> str:
    return " ".join(section_raw(code, n).split())


def assigned(code: str) -> list[str]:
    """Left-hand sides of ':=' assignments (comments removed)."""
    return re.findall(r"([A-Za-z_][\w.\[\]]*)\s*:=", strip_comments(code))


def case_states(impl: str) -> dict[int, str] | None:
    """{state number: code of that state} from 'CASE iState OF ... END_CASE' (None if missing)."""
    m = re.search(r"CASE\s+iState\s+OF(.*)END_CASE", strip_comments(impl), re.S | re.I)
    if not m:
        return None
    body = m.group(1)
    # cut the CASE-level ELSE (last ELSE line not followed by an END_IF)
    for e in reversed(list(re.finditer(r"^\s*ELSE\s*$", body, re.M))):
        if not re.search(r"\bEND_IF\b", body[e.end():]):
            body = body[:e.start()]
            break
    labels = list(re.finditer(r"^\s*(\d+)\s*:(?!=)", body, re.M))
    states = {}
    for i, lab in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(body)
        n = int(lab.group(1))
        states[n] = states.get(n, "") + body[lab.end():end] if n in states else body[lab.end():end]
    return states


def state_labels(impl: str) -> list[int]:
    m = re.search(r"CASE\s+iState\s+OF(.*)END_CASE", strip_comments(impl), re.S | re.I)
    return [int(x) for x in re.findall(r"^\s*(\d+)\s*:(?!=)", m.group(1), re.M)] if m else []


# ---------------------------------------------------------------- checks

def run_checks(current: str, code: str, optional: dict | None = None) -> list[Finding]:
    """All checks. optional: {'state_exits': bool, 'unreachable': bool} (default on)."""
    opt = {"state_exits": True, "unreachable": True, **(optional or {})}
    f: list[Finding] = []
    decl, impl = split_decl(code)

    # --- structure (core)
    if not code.lstrip().upper().startswith("PROGRAM PLC_PRG"):
        f.append(Finding(ERROR, "start", "The code does not start with 'PROGRAM PLC_PRG'."))
    if re.search(r"^\s*END_PROGRAM", code, re.M | re.I):
        f.append(Finding(ERROR, "end_program", "The code contains END_PROGRAM. CODESYS does not use it."))
    for n in LOCKED_SECTIONS:
        if section_norm(current, n) and section_norm(code, n) != section_norm(current, n):
            f.append(Finding(ERROR, "locked_section",
                             f"Section {n} was changed or its '// ---------- {n}.' line is missing. "
                             f"Sections {', '.join(map(str, LOCKED_SECTIONS))} must stay exactly as they are."))

    # --- banned constructs (core)
    body = strip_comments(code)
    for pattern, what in BANNED.items():
        if re.search(pattern, body):
            f.append(Finding(ERROR, "banned", f"Not allowed in generated code: {what}."))

    # --- write protection (core): GVL_IO only in section 6, inputs only in section 1
    outside6 = impl.replace(section_raw(code, 6), "")
    for target in sorted({a for a in assigned(outside6) if a.startswith("GVL_IO.")}):
        f.append(Finding(ERROR, "gvl_write", f"'{target}' is written outside section 6. "
                                             f"Only section 6 may write GVL_IO (sensors must never be faked)."))
    inputs = {a for a in assigned(section_raw(current, 1)) if not a.startswith("GVL_IO")}
    outside1 = impl.replace(section_raw(code, 1), "")
    for target in sorted(inputs & set(assigned(outside1))):
        f.append(Finding(ERROR, "input_write", f"Input variable '{target}' is written outside section 1. "
                                               f"Inputs come only from the sensors."))

    # --- state machine (core)
    states = case_states(impl)
    if states is None:
        f.append(Finding(ERROR, "case", "No 'CASE iState OF ... END_CASE' found."))
        states = {}
    labels = state_labels(impl)
    doubles = sorted({s for s in labels if labels.count(s) > 1})
    if doubles:
        f.append(Finding(ERROR, "unique_states", f"State numbers used more than once: {doubles}."))
    if 900 in states and re.search(r"\biState\s*:=", states[900]):
        f.append(Finding(ERROR, "fault_latch", "State 900 (FAULT) must not leave by itself; only bStop clears it."))
    if 900 not in states and 900 in state_labels(current):
        f.append(Finding(ERROR, "fault_latch", "State 900 (FAULT) was removed."))
    if not re.search(r"bWatch\s*:=", body) or not re.search(r"tWatch\s*\(", body):
        f.append(Finding(ERROR, "watchdog", "The watchdog (bWatch / tWatch) is missing."))
    if len(re.findall(r"\bbAuto\s*:=\s*FALSE", body)) < 2:
        f.append(Finding(ERROR, "stop_clears_auto", "bStop and bManual must both keep 'bAuto := FALSE'."))
    if "tBoot.Q" not in body:
        f.append(Finding(ERROR, "boot_delay", "The boot delay (tBoot.Q) on the automatic start was removed."))

    # --- state machine (optional)
    if opt["state_exits"]:
        for n, block in sorted(states.items()):
            if n != 900 and not re.search(r"\biState\s*:=", block):
                f.append(Finding(ERROR, "state_exit", f"State {n} has no way out (no 'iState :=')."))
    if opt["unreachable"]:
        targets = {int(x) for x in re.findall(r"\biState\s*:=\s*(\d+)", body)}
        for n in sorted(states):
            if n not in (0,) and n not in targets:
                f.append(Finding(WARNING, "unreachable", f"State {n} is never entered (unreachable)."))
    return f


def errors(findings: list[Finding]) -> list[Finding]:
    return [x for x in findings if x.severity == ERROR]


# ---------------------------------------------------------------- risk level

def declared_names(decl: str) -> set[str]:
    names = set()
    for line in strip_comments(decl).splitlines():
        if ":" in line and not re.match(r"\s*(VAR|END_VAR|PROGRAM)", line):
            names |= {n.strip() for n in line.split(":")[0].split(",") if n.strip()}
    return names


def risk_level(current: str, code: str) -> tuple[str, list[str]]:
    """'constants' (only VAR CONSTANT values), 'logic' (code changed, same structure),
    'structure' (new/removed states, variables or timers). Returns (level, reasons)."""
    cur_d, cur_i = split_decl(current)
    new_d, new_i = split_decl(code)
    reasons = []
    added = declared_names(new_d) - declared_names(cur_d)
    removed = declared_names(cur_d) - declared_names(new_d)
    if added:
        reasons.append(f"new variables/timers: {', '.join(sorted(added))}")
    if removed:
        reasons.append(f"removed variables: {', '.join(sorted(removed))}")
    s_new, s_cur = set(state_labels(new_i)), set(state_labels(cur_i))
    if s_new - s_cur:
        reasons.append(f"new states: {sorted(s_new - s_cur)}")
    if s_cur - s_new:
        reasons.append(f"removed states: {sorted(s_cur - s_new)}")
    if reasons:
        return "structure", reasons
    if " ".join(strip_comments(cur_i).split()) != " ".join(strip_comments(new_i).split()):
        return "logic", ["code in the state machine / timers changed"]
    if " ".join(cur_d.split()) != " ".join(new_d.split()):
        return "constants", ["only declarations/constant values changed"]
    return "none", ["no change"]
