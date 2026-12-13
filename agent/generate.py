"""
generate.py - stage 1 of the agent: request -> new PLC_PRG code.

What it does:
  1. reads the machine description and the current PLC_PRG
  2. sends both to Gemini together with your request
  3. cleans the answer (removes ``` fences and END_PROGRAM, which CODESYS does not use)
  4. checks that the safety sections (5 and 6) were not changed
  5. saves everything in agent/runs/<time>/ (this is your research log)

It does NOT touch CODESYS yet.

Usage (inside the venv, in the agent folder):
  python generate.py "make the drilling time 5 seconds"
Optional model choice:
  $env:GEMINI_MODEL = "gemini-3.5-flash-lite"
"""

import datetime
import json
import os
import re
import sys
from pathlib import Path

from google import genai
from google.genai import types

AGENT_DIR = Path(__file__).resolve().parent
REPO_DIR = AGENT_DIR.parent
MACHINE_FILE = AGENT_DIR / "machine_description.md"
PLC_FILE = REPO_DIR / "source_code" / "src" / "PLC_PRG.st"
RUNS_DIR = AGENT_DIR / "runs"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")

SYSTEM_RULES = """You are a PLC engineer. You change an existing CODESYS IEC 61131-3 Structured Text program.
Follow the machine description and its rules exactly.
Return the COMPLETE new PLC_PRG in ONE ```st code block, in the same layout as the current program:
first 'PROGRAM PLC_PRG', then the VAR CONSTANT and VAR blocks, then the code (sections 1 to 6).
Do NOT write END_PROGRAM. Do NOT change sections 1, 3, 5 and 6.
Keep every existing comment line that starts with '// ----------'.
After the code block, write 2-5 short lines that explain what you changed."""


def section(text: str, number: int) -> str:
    """Return the text of one '// ---------- N.' section, whitespace-normalised."""
    match = re.search(rf"// -+ {number}\..*?(?=// -+ \d+\.|\Z)", text, re.S)
    return " ".join(match.group(0).split()) if match else ""


def clean_code(answer: str) -> str:
    """Take the first code block and remove END_PROGRAM."""
    match = re.search(r"```(?:st|iecst|pascal)?\s*\n(.*?)```", answer, re.S | re.I)
    code = match.group(1) if match else answer
    code = re.sub(r"^\s*END_PROGRAM\s*;?\s*$", "", code, flags=re.M | re.I)
    return code.strip() + "\n"


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit('Usage: python generate.py "your request"')
    request = sys.argv[1]

    for f in (MACHINE_FILE, PLC_FILE):
        if not f.exists():
            sys.exit(f"Missing file: {f}")
    machine = MACHINE_FILE.read_text(encoding="utf-8")
    current = PLC_FILE.read_text(encoding="utf-8")

    prompt = (
        f"# Machine description\n\n{machine}\n\n"
        f"# Current PLC_PRG\n\n```st\n{current}\n```\n\n"
        f"# Request\n\n{request}\n"
    )

    client = genai.Client()
    started = datetime.datetime.now()
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(system_instruction=SYSTEM_RULES, temperature=0.2),
    )
    seconds = (datetime.datetime.now() - started).total_seconds()
    answer = response.text or ""
    code = clean_code(answer)

    # --- simple checks before anything goes near CODESYS ---
    problems = []
    if not code.lstrip().upper().startswith("PROGRAM PLC_PRG"):
        problems.append("code does not start with PROGRAM PLC_PRG")
    for n in (5, 6):
        if section(current, n) and section(code, n) != section(current, n):
            problems.append(f"section {n} (safety / outputs) was changed")

    # --- save the run (research log) ---
    run_dir = RUNS_DIR / started.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)
    (run_dir / "request.txt").write_text(request, encoding="utf-8")
    (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    (run_dir / "answer.txt").write_text(answer, encoding="utf-8")
    (run_dir / "PLC_PRG.st").write_text(code, encoding="utf-8")
    (run_dir / "meta.json").write_text(json.dumps({
        "time": started.isoformat(timespec="seconds"),
        "model": MODEL,
        "request": request,
        "seconds": round(seconds, 1),
        "checks_passed": not problems,
        "problems": problems,
    }, indent=2), encoding="utf-8")

    print(f"Model: {MODEL}  ({seconds:.1f} s)")
    print(f"Saved in: {run_dir}")
    print("\n----- What Gemini says it changed -----")
    print(answer.split("```")[-1].strip() or "(no explanation)")
    print("\n----- Checks -----")
    print("PASSED" if not problems else "FAILED:\n  - " + "\n  - ".join(problems))


if __name__ == "__main__":
    main()
