"""
approvals.py - a person approves or rejects ONE exact tested program (R11, code-hash gate).

- Only a run with status PASS can be approved.
- The approval stores the sha256 of the exact code that passed build + simulation.
- Deploy (stage 5, later) must call verify(): it refuses code whose hash differs from the approval.
- Every decision is appended to runs/approvals.jsonl (never rewritten) and written to
  runs/<run>/DECISION.json.
"""

import datetime
import getpass
import hashlib
import json
from pathlib import Path

import audit
from generate import RUNS_DIR

LOG_FILE = RUNS_DIR / "approvals.jsonl"


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class ApprovalError(Exception):
    pass


def _record(run_dir: Path, entry: dict) -> dict:
    entry = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "user": getpass.getuser(),
             "run": run_dir.name, **entry}
    LOG_FILE.parent.mkdir(exist_ok=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:          # append only
        f.write(json.dumps(entry) + "\n")
    (run_dir / "DECISION.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")
    audit.log_event("decision", **{k: v for k, v in entry.items() if k not in ("time", "user")})
    return entry


def approve(result: dict, reviewed_structure: bool = False, path_confirmed: bool = False,
            comment: str = "") -> dict:
    """Approve the final code of a PASS run. Raises ApprovalError if a gate is not met."""
    if result.get("status") != "PASS" or not result.get("final_code"):
        raise ApprovalError("Only a run that PASSED build and simulation can be approved.")
    if result.get("risk") == "structure" and not reviewed_structure:
        raise ApprovalError("The state structure changed: tick 'I reviewed the changed states' first.")
    if result.get("path_needs_confirm") and not path_confirmed:
        raise ApprovalError("The expected path came from the AI: confirm it first.")
    run_dir = Path(result["run_dir"])
    code = Path(result["final_code"]).read_text(encoding="utf-8")
    return _record(run_dir, {"decision": "APPROVED", "sha256": code_hash(code), "request": result["request"],
                             "risk": result.get("risk"), "path": result.get("path"), "comment": comment})


def reject(result: dict, reason: str) -> dict:
    if not reason.strip():
        raise ApprovalError("Write why you reject it (this helps the next request).")
    return _record(Path(result["run_dir"]), {"decision": "REJECTED", "request": result["request"],
                                             "comment": reason.strip()})


def decision(run_dir: str | Path) -> dict | None:
    p = Path(run_dir) / "DECISION.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def adopt(run_dir: str | Path, target: Path, backup_dir: Path) -> Path:
    """Make an APPROVED program the new current PLC_PRG (source_code/src/PLC_PRG.st).
    The hash must still match the approval. The old file is copied to backup_dir first
    (and stays in git). Returns the backup path."""
    run_dir = Path(run_dir)
    code = (run_dir / "PLC_PRG_final.st").read_text(encoding="utf-8")
    d = verify(run_dir, code)
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"PLC_PRG-{datetime.datetime.now():%Y%m%d-%H%M%S}.st"
    backup.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = target.with_suffix(".tmp")
    tmp.write_text(code, encoding="utf-8")
    tmp.replace(target)                                     # atomic
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"time": datetime.datetime.now().isoformat(timespec="seconds"),
                            "user": getpass.getuser(), "run": run_dir.name, "decision": "ADOPTED",
                            "sha256": d["sha256"], "backup": str(backup)}) + "\n")
    audit.log_event("adopted", run=run_dir.name, sha256=d["sha256"], target=str(target), backup=str(backup))
    return backup


def verify(run_dir: str | Path, code: str) -> dict:
    """For deploy: the run must be APPROVED and the code must be byte-identical to what was approved."""
    d = decision(run_dir)
    if not d or d.get("decision") != "APPROVED":
        raise ApprovalError("This program is not approved.")
    if code_hash(code) != d["sha256"]:
        raise ApprovalError("The code differs from the approved, tested code (hash mismatch). Not deployable.")
    return d
