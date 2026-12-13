"""
config.py - agent settings (no secrets), stored in agent/config.json (git-ignored).

Validated with pydantic: a bad value is rejected when saving; a broken file
falls back to the defaults (and the error is reported, not hidden).
"""

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

CONFIG_FILE = Path(__file__).resolve().parent / "config.json"


class AISettings(BaseModel):
    provider: str = "gemini"
    model: str = Field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.5-flash"))

    fallback_enabled: bool = True
    fallback_provider: str = "gemini"
    fallback_model: str = "gemini-3.8-flash"

    temperature: float | None = Field(0.2, ge=0.0, le=2.0)   # None = do not send (provider default)
    max_output_tokens: int = Field(32000, ge=0, le=200000)    # 0 = provider default
    timeout_s: float = Field(180, ge=5, le=1800)
    retries: int = Field(2, ge=0, le=10)                      # extra attempts on 429/5xx/timeout
    retry_wait_s: float = Field(10, ge=0, le=120)             # first wait; doubles each attempt
    max_tries: int = Field(3, ge=1, le=5)                     # generate-check-build-simulate loops
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    ollama_num_ctx: int = Field(32768, ge=2048, le=262144)    # Ollama default (~4k) is too small
    extra_instructions: str = Field("", max_length=4000)      # added to the system prompt
    base_urls: dict[str, str] = Field(default_factory=lambda: {"ollama": "http://localhost:11434"})


class Settings(BaseModel):
    ai: AISettings = Field(default_factory=AISettings)


def load_settings(path: Path = CONFIG_FILE) -> tuple[Settings, str | None]:
    """Returns (settings, error). On a missing file: defaults, no error."""
    if not path.exists():
        return Settings(), None
    try:
        return Settings.model_validate(json.loads(path.read_text(encoding="utf-8"))), None
    except (ValidationError, json.JSONDecodeError) as e:
        return Settings(), f"{path.name} is invalid, using defaults: {e}"


def save_settings(settings: Settings, path: Path = CONFIG_FILE) -> None:
    Settings.model_validate(settings.model_dump())      # validate again before writing
    tmp = path.with_suffix(".tmp")
    tmp.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)
