"""
secrets_store.py - API keys for the AI providers.

Where a key comes from (first match wins):
  1. agent/.env   (written by the AI settings page when you type a key)
  2. the environment variable with the same name (e.g. GEMINI_API_KEY)

Rules:
  - agent/.env is git-ignored and readable only by the current user
    (Windows: icacls, Linux/Pi: chmod 600).
  - Keys are never printed, logged or returned to the GUI - only masked().
"""

import os
import subprocess
import sys
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"


def _read(path: Path) -> dict[str, str]:
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"').strip("'")
    return values


def _restrict(path: Path) -> None:
    """Make the file readable/writable only by the current user."""
    if sys.platform == "win32":
        user = os.environ.get("USERNAME", "")
        if user:
            # remove inherited rights, then give only the current user full control
            subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                           capture_output=True, check=False)
    else:
        os.chmod(path, 0o600)


def _write(path: Path, values: dict[str, str]) -> None:
    text = "# API keys for the agent. Git-ignored. Do not share or commit.\n"
    text += "".join(f"{k}={v}\n" for k, v in sorted(values.items()) if v)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    _restrict(tmp)
    os.replace(tmp, path)
    _restrict(path)


def get_secret(name: str, path: Path = ENV_FILE) -> str | None:
    """The key value (only for passing to an SDK - never show or log it)."""
    return _read(path).get(name) or os.environ.get(name) or None


def secret_source(name: str, path: Path = ENV_FILE) -> str:
    """'file', 'environment' or 'not set'."""
    if _read(path).get(name):
        return "file"
    if os.environ.get(name):
        return "environment"
    return "not set"


def set_secret(name: str, value: str, path: Path = ENV_FILE) -> None:
    value = value.strip()
    if not value or "\n" in value or "=" in name:
        raise ValueError("invalid key")
    values = _read(path)
    values[name] = value
    _write(path, values)
    if path == ENV_FILE:
        import audit
        audit.log_event("key_saved", key=name)            # the NAME only, never the value


def delete_secret(name: str, path: Path = ENV_FILE) -> None:
    values = _read(path)
    if name in values:
        del values[name]
        _write(path, values)
        if path == ENV_FILE:
            import audit
            audit.log_event("key_removed", key=name)


def masked(name: str, path: Path = ENV_FILE) -> str:
    """e.g. '••••••••3f9A' - safe to show in the GUI."""
    value = get_secret(name, path)
    if not value:
        return "not set"
    return "•" * 8 + (value[-4:] if len(value) > 12 else "")
