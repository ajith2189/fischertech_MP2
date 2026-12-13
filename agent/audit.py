"""
audit.py - append-only audit log with a hash chain (R12).

Every line of runs/audit.jsonl is one JSON event. Each event stores the sha256 of the previous
line ("prev"), so deleting or editing a line breaks the chain and verify() reports where.
Never write secrets here: only provider names, file names, hashes, decisions.
"""

import datetime
import getpass
import hashlib
import json
import threading
from pathlib import Path

AUDIT_FILE = Path(__file__).resolve().parent / "runs" / "audit.jsonl"
GENESIS = "0" * 64
_lock = threading.Lock()


def _hash(line: str) -> str:
    return hashlib.sha256(line.encode("utf-8")).hexdigest()


def _last_hash(path: Path) -> str:
    if not path.exists() or path.stat().st_size == 0:
        return GENESIS
    with path.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 65536))
        lines = f.read().decode("utf-8").splitlines()
    return _hash(lines[-1]) if lines else GENESIS


def log_event(event: str, path: Path | None = None, **data) -> dict:
    """Append one event. Never raises (the audit log must not break a run); returns the entry."""
    path = path or AUDIT_FILE
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            entry = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
                     "user": getpass.getuser(), "event": event, **data, "prev": _last_hash(path)}
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            return entry
    except Exception as e:  # noqa: BLE001
        return {"event": event, "error": repr(e)}


def read(path: Path | None = None) -> list[dict]:
    path = path or AUDIT_FILE
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def verify(path: Path | None = None) -> tuple[bool, str]:
    """(ok, message). Checks that every line points at the hash of the line before it."""
    path = path or AUDIT_FILE
    if not path.exists():
        return True, "no audit log yet"
    prev = GENESIS
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    for i, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            return False, f"line {i} is not valid JSON (edited?)"
        if entry.get("prev") != prev:
            return False, f"chain broken at line {i}: a line before it was changed or deleted"
        prev = _hash(line)
    return True, f"chain intact ({len(lines)} events)"
