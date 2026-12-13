"""
smoke_test.py - quick checks for everything that does not need CODESYS.

Run (in the agent folder, venv active):
  python tests/smoke_test.py          # offline, ~10 s
  python tests/smoke_test.py --live   # + one tiny real request to the configured main model
Exit code 0 = all passed.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT))
os.chdir(AGENT)

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# ---------------------------------------------------------------- secrets
import secrets_store as ss  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / ".env"
    ss.set_secret("TEST_KEY_XYZ", "abcdefghijklmnop1234", f)
    check("secret saved and read", ss.get_secret("TEST_KEY_XYZ", f) == "abcdefghijklmnop1234")
    check("secret masked (only last 4)", ss.masked("TEST_KEY_XYZ", f) == "••••••••1234")
    check("secret source = file", ss.secret_source("TEST_KEY_XYZ", f) == "file")
    if sys.platform == "win32":
        acl = subprocess.run(["icacls", str(f)], capture_output=True, text=True).stdout
        others = [l for l in acl.splitlines()[:-2] if "(" in l and os.environ["USERNAME"] not in l]
        check("secret file only readable by current user", not others, acl)
    ss.delete_secret("TEST_KEY_XYZ", f)
    check("secret deleted", ss.get_secret("TEST_KEY_XYZ", f) is None)
    try:
        ss.set_secret("TEST_KEY_XYZ", "a\nb", f)
        check("multi-line key rejected", False)
    except ValueError:
        check("multi-line key rejected", True)

ignored = subprocess.run(["git", "check-ignore", "agent/.env", "agent/config.json"], cwd=AGENT.parent,
                         capture_output=True, text=True).stdout
check("agent/.env and config.json are git-ignored", "agent/.env" in ignored and "agent/config.json" in ignored)
tracked = subprocess.run(["git", "ls-files", "agent/.env"], cwd=AGENT.parent, capture_output=True, text=True).stdout
check("agent/.env is not tracked", tracked.strip() == "")

# ---------------------------------------------------------------- config
from pydantic import ValidationError  # noqa: E402

import config  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "config.json"
    s, err = config.load_settings(p)
    check("defaults load without file", err is None and s.ai.max_tries == 3)
    s.ai.model = "unit-test-model"
    config.save_settings(s, p)
    check("settings round-trip", config.load_settings(p)[0].ai.model == "unit-test-model")
    p.write_text('{"ai": {"temperature": 9}}')
    s2, err = config.load_settings(p)
    check("invalid config -> defaults + error", err is not None and s2.ai.temperature == 0.2)
try:
    config.AISettings(max_tries=99)
    check("max_tries 99 rejected", False)
except ValidationError:
    check("max_tries 99 rejected", True)

# ---------------------------------------------------------------- providers
import llm  # noqa: E402
import providers  # noqa: E402
from providers import REGISTRY, LLMError, LLMResponse, Provider  # noqa: E402

check("4 providers registered", {"gemini", "claude", "openai", "ollama"} <= set(REGISTRY), str(list(REGISTRY)))


class FakeFail(Provider):
    name, label, key_env = "fake_fail", "Fake fail", None
    calls = 0

    def complete(self, req):
        FakeFail.calls += 1
        raise LLMError("unavailable", self.name, "503 overloaded")

    def list_models(self):
        return ["m"]


class FakeOK(Provider):
    name, label, key_env = "fake_ok", "Fake ok", None

    def complete(self, req):
        return LLMResponse(text="ok", provider=self.name, model=req.model, seconds=0.0)

    def list_models(self):
        return ["m"]


providers.register(FakeFail)
providers.register(FakeOK)
ai = config.AISettings(provider="fake_fail", model="m", fallback_provider="fake_ok", fallback_model="m2",
                       retries=2, retry_wait_s=1)
waits = []
r = llm.generate(ai, "sys", "prompt", log=lambda *_: None, sleep=waits.append)
check("retry then fallback", r.provider == "fake_ok" and FakeFail.calls == 3 and len(waits) == 2,
      f"calls={FakeFail.calls} waits={waits}")
check("backoff doubles (with jitter)", 0.8 <= waits[0] <= 1.2 and 1.6 <= waits[1] <= 2.4, str(waits))
try:
    llm.generate(ai.model_copy(update={"fallback_enabled": False}), "s", "p", log=lambda *_: None,
                 sleep=lambda *_: None)
    check("no fallback -> error raised", False)
except LLMError as e:
    check("no fallback -> error raised", e.kind == "unavailable")
del REGISTRY["fake_fail"], REGISTRY["fake_ok"]

ollama = llm.make_provider("ollama", config.AISettings(base_urls={"ollama": "http://127.0.0.1:9"}))
try:
    ollama.list_models()
    check("ollama unreachable -> network error", False)
except LLMError as e:
    check("ollama unreachable -> network error", e.kind == "network")

for name in ("claude", "openai"):
    p = REGISTRY[name](api_key="x")
    if not p.installed():
        try:
            p.complete(providers.LLMRequest(system="s", prompt="p", model="m"))
            check(f"{name} not installed -> clear error", False)
        except LLMError as e:
            check(f"{name} not installed -> clear error", e.kind == "not_installed")

# ---------------------------------------------------------------- orchestrator helpers
from orchestrator import build_errors, build_prompt, text_checks  # noqa: E402

good = (AGENT.parent / "source_code" / "src" / "PLC_PRG.st").read_text(encoding="utf-8")
check("text checks pass known-good code", text_checks(good, good) == [])
check("text checks catch changed section 5",
      text_checks(good, good.replace("IF bS1Front THEN qS1Fwd  := FALSE; END_IF", "")) != [])
check("build errors parsed", build_errors("ERRORS=1\nMSG: ------ Build started\nMSG: C0046: x\n"
                                          "MSG: Compile complete -- 1 errors")[0] == 1)
check("request is fenced in the prompt", "<<<REQUEST\nhi\nREQUEST>>>" in build_prompt("m", "c", "hi", None, None))

# ---------------------------------------------------------------- phase 2: checks, risk, engineering
import checks  # noqa: E402

def rules(code):
    return {x.rule for x in checks.errors(checks.run_checks(good, code))}

cases = {
    "gvl_write": good.replace("    0:  // IDLE", "    0:  // IDLE\n        GVL_IO.byBK_In.4 := TRUE;"),
    "input_write": good.replace("    0:  // IDLE", "    0:  // IDLE\n        bLB_Load := TRUE;"),
    "banned": good.replace("    0:  // IDLE", "    0:  // IDLE\n        x := ADR(iState);"),
    "fault_latch": good.replace("    900: // FAULT - everything off, set bStop to acknowledge\n        ;",
                                "    900: // FAULT\n        iState := 0;"),
    "state_exit": good.replace("IF bS1Rear AND bS2Rear THEN iState := 20; END_IF", ""),
    "stop_clears_auto": good.replace("    bStop := FALSE;\n    bAuto := FALSE;", "    bStop := FALSE;"),
    "boot_delay": good.replace("(bAuto AND tBoot.Q)", "bAuto"),
}
for rule, code in cases.items():
    check(f"check '{rule}' catches its violation", code != good and rule in rules(code), str(rules(code)))
check("known-good code has no check errors", rules(good) == set(), str(rules(good)))
check("risk: constant change = constants",
      checks.risk_level(good, good.replace("T#3S;   // drilling", "T#5S;   // drilling"))[0] == "constants")
check("risk: new state = structure",
      checks.risk_level(good, good.replace("    900: // FAULT", "    120: iState := 20;\n    900: // FAULT"))[0]
      == "structure")
check("risk: changed transition = logic",
      checks.risk_level(good, good.replace("IF tDrill.Q THEN iState := 95", "IF tDrill.Q AND bRun THEN iState := 95"))[0]
      == "logic")
try:
    config.EngineeringSettings(sim_project=config.EngineeringSettings().pi_project)
    check("SIM project = Pi project rejected", False)
except ValidationError:
    check("SIM project = Pi project rejected", True)
build_out = ("ERRORS=0\nMSG: ------ Build started\nMSG: The code 'GVL_IO.byBK_Out;\n' has no effect. Is this the intent?\n"
             "MSG: C0371: Variable 'x' is never used\nMSG: Compile complete -- 0 errors, 2 warnings")
check("new compiler warning detected, known one ignored",
      build_errors(build_out, config.DEFAULT_KNOWN_WARNINGS) == (0, "C0371: Variable 'x' is never used"))

# ---------------------------------------------------------------- GUI pages render
from streamlit.testing.v1 import AppTest  # noqa: E402

# ---------------------------------------------------------------- phase 3: scenarios, path, charts
import charts  # noqa: E402

for bad, why in ((dict(name="s", expect="stop"), "stop without stop_at_state"),
                 (dict(name="s", expect="fault", stuck_input=8), "fault without fault_state"),
                 (dict(name="bad name!"), "name with spaces")):
    try:
        config.Scenario(**bad)
        check(f"scenario rejected: {why}", False)
    except ValidationError:
        check(f"scenario rejected: {why}", True)
for bad_path, why in (([20, 30, 900, 20], "900 in path"), ([30, 40, 20], "path not starting with 20")):
    try:
        config.SimulationSettings(expected_path=bad_path)
        check(f"path rejected: {why}", False)
    except ValidationError:
        check(f"path rejected: {why}", True)
check("default scenarios valid and named uniquely", len({s.name for s in config.SimulationSettings().scenarios}) == 4)
trace = [[20, 0.0, 0], [30, 0.7, 0x0100], [35, 2.7, 0x0100], [40, 3.7, 0x0201], [40, 4.0, 0x0200], [900, 5.0, 0]]
segs = charts.state_segments(trace)
check("chart: state segments merge repeated states",
      [s["state"] for s in segs] == [20, 30, 35, 40, 900] and segs[3]["seconds"] == 1.3, str(segs))
outs = {(o["output"], o["start"], o["end"]) for o in charts.output_segments(trace)}
check("chart: output on-intervals", outs == {("Q5 feed belt", 0.7, 3.7), ("Q1 slider 1 fwd", 3.7, 4.0),
                                             ("Q6 milling belt", 3.7, 5.0)}, str(outs))
check("chart: builds", charts.timing_chart(trace) is not None and charts.timing_chart([]) is None)

for page in ("app.py", "views/generate.py", "views/simulation.py", "views/ai_settings.py", "views/engineering.py"):
    at = AppTest.from_file(str(AGENT / page), default_timeout=30).run()
    check(f"{page} renders without exceptions", not at.exception, str(at.exception))

# ---------------------------------------------------------------- live (optional)
if "--live" in sys.argv:
    s, _ = config.load_settings()
    try:   # through the full chain: retries + fallback, like a real run
        r = llm.generate(s.ai, "You are a connection test.", "Reply with the single word OK.",
                         log=lambda m: print("    " + m))
        check("live test via llm.generate (retries + fallback)", bool(r.text.strip()))
        print(f"     answered by {r.provider}/{r.model} in {r.seconds:.1f} s: {r.text.strip()[:40]!r}")
    except LLMError as e:
        check("live test via llm.generate (retries + fallback)", False, f"{e.kind}: {e.message[:200]}")

print(f"\n{'ALL PASSED' if not failures else f'{len(failures)} FAILED: {failures}'}")
sys.exit(1 if failures else 0)
