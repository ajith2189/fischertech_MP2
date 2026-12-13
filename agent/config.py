"""
config.py - agent settings (no secrets), stored in agent/config.json (git-ignored).

Validated with pydantic: a bad value is rejected when saving; a broken file
falls back to the defaults (and the error is reported, not hidden).
"""

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

CONFIG_FILE = Path(__file__).resolve().parent / "config.json"


class AISettings(BaseModel):
    provider: str = "gemini"
    # gemini-3.5-flash is retired (rerouted) and often overloaded -> 3.8 first, 3.5 as fallback
    model: str = Field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"))

    fallback_enabled: bool = True
    fallback_provider: str = "gemini"
    fallback_model: str = "gemini-3.5-flash"

    temperature: float | None = Field(0.2, ge=0.0, le=2.0)   # None = do not send (provider default)
    max_output_tokens: int = Field(32000, ge=0, le=200000)    # 0 = provider default
    timeout_s: float = Field(300, ge=5, le=1800)              # streamed: max wait for the next piece
    retries: int = Field(2, ge=0, le=10)                      # extra attempts on 429/5xx/timeout
    retry_wait_s: float = Field(10, ge=0, le=120)             # first wait; doubles each attempt
    max_tries: int = Field(3, ge=1, le=5)                     # generate-check-build-simulate loops
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    gemini_thinking: Literal["default", "minimal", "low", "medium", "high", "xhigh"] = "default"
    ollama_num_ctx: int = Field(32768, ge=2048, le=262144)    # Ollama default (~4k) is too small
    extra_instructions: str = Field("", max_length=4000)      # added to the system prompt
    base_urls: dict[str, str] = Field(default_factory=lambda: {"ollama": "http://localhost:11434"})
    # optional second opinion after a PASS (advice only, never blocks)
    reviewer_enabled: bool = False
    reviewer_provider: str = "gemini"
    reviewer_model: str = "gemini-3.8-flash"


REPO = Path(__file__).resolve().parent.parent

# exact texts of build messages that existed before the agent (not caused by generated code)
DEFAULT_KNOWN_WARNINGS = [
    "The attribute symbol is unknown and will be ignored",
    "The code 'GVL_IO.byBK_Out;",
    "The code 'GVL_IO.byBK_In;",
    "The code 'GVL_IO.byDO16_0;",
    "The code 'GVL_IO.byDO16_1;",
    "The code 'GVL_IO.byDI16_0;",
    "The code 'GVL_IO.byDI16_1;",
    "' has no effect. Is this the intent?",
]


class EngineeringSettings(BaseModel):
    codesys_exe: str = r"C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe"
    codesys_profile: str = "CODESYS V3.5 SP22 Patch 4"
    sim_project: str = str(REPO / "source_code" / "Fischertechnik_SIM.project")
    pi_project: str = str(REPO / "source_code" / "Fischertechnik_Pi_Test.project")
    codesys_timeout_s: int = Field(180, ge=30, le=1800)   # kill CODESYS after this (hidden dialog)
    known_warnings: list[str] = Field(default_factory=lambda: list(DEFAULT_KNOWN_WARNINGS))
    new_warnings_fail: bool = False      # True = a NEW compiler warning fails the try
    check_state_exits: bool = True       # every state (except 900) needs an 'iState :=' way out
    warn_unreachable: bool = True        # warn about states that are never entered
    task_cycle_ms: int = Field(4, ge=1, le=1000)          # information (set in the CODESYS task)

    @model_validator(mode="after")
    def _safe_paths(self):
        for p in (self.sim_project, self.pi_project):
            if not p.lower().endswith(".project"):
                raise ValueError(f"not a CODESYS project file: {p}")
        if Path(self.sim_project).resolve() == Path(self.pi_project).resolve():
            raise ValueError("The SIM project must not be the real Pi project")
        return self


DEFAULT_PATH = [20, 30, 35, 40, 50, 60, 65, 70, 90, 95, 96, 97, 100, 110, 20]


class Scenario(BaseModel):
    """One simulation test. expect: 'cycle' = the expected path for every piece, no 900;
    'stop' = bStop pulsed when stop_at_state is reached -> state 0, outputs off, no restart;
    'fault' = a stuck input must end in 900 with iFaultState = fault_state."""
    name: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    enabled: bool = True
    expect: Literal["cycle", "stop", "fault"] = "cycle"
    pieces: int = Field(1, ge=1, le=5)
    stop_at_state: int | None = None
    stuck_input: int = Field(0, ge=0, le=9)          # 0 none, 1..9 = I1..I9
    stuck_value: bool = True                          # raw value (light barrier TRUE = beam free)
    fault_state: int | None = None
    timeout_s: int = Field(60, ge=5, le=600)

    @model_validator(mode="after")
    def _consistent(self):
        if self.expect == "stop" and self.stop_at_state is None:
            raise ValueError(f"{self.name}: 'stop' needs stop_at_state")
        if self.expect == "fault" and (self.stuck_input == 0 or self.fault_state is None):
            raise ValueError(f"{self.name}: 'fault' needs stuck_input and fault_state")
        return self


DEFAULT_SCENARIOS = [
    Scenario(name="normal_1_piece"),
    Scenario(name="two_pieces", pieces=2, timeout_s=120, enabled=False),
    Scenario(name="stop_during_milling", expect="stop", stop_at_state=60, timeout_s=40),
    Scenario(name="drill_sensor_stuck", expect="fault", stuck_input=8, stuck_value=True, fault_state=70,
             timeout_s=60),
]


class SimulationSettings(BaseModel):
    expected_path: list[int] = Field(default_factory=lambda: list(DEFAULT_PATH), min_length=2)
    scenarios: list[Scenario] = Field(default_factory=lambda: [s.model_copy() for s in DEFAULT_SCENARIOS])
    codesys_timeout_s: int = Field(600, ge=60, le=3600)   # the whole simulation script

    @model_validator(mode="after")
    def _path(self):
        if self.expected_path[0] != 20 or self.expected_path[-1] != 20:
            raise ValueError("the expected path must start and end with 20 (waiting for a piece)")
        if 900 in self.expected_path:
            raise ValueError("900 (FAULT) cannot be part of the expected path")
        names = [s.name for s in self.scenarios]
        if len(names) != len(set(names)):
            raise ValueError("scenario names must be unique")
        return self


class Settings(BaseModel):
    ai: AISettings = Field(default_factory=AISettings)
    engineering: EngineeringSettings = Field(default_factory=EngineeringSettings)
    simulation: SimulationSettings = Field(default_factory=SimulationSettings)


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
    before = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)
    if path == CONFIG_FILE:                              # audit only the real settings (no secrets in them)
        import audit
        after = settings.model_dump()
        changed = [f"{sec}.{k}" for sec in after for k in after[sec]
                   if before.get(sec, {}).get(k) != after[sec][k]]
        audit.log_event("settings_saved", changed=changed[:40])
