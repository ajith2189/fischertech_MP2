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

# ---------------------------------------------------------------- phase 3b: AI-proposed expected path
from orchestrator import decide_path, parse_path  # noqa: E402

P = config.DEFAULT_PATH
skip_mill = [20, 30, 35, 40, 50, 70, 90, 95, 96, 97, 100, 110, 20]
check("path parsed from the answer", parse_path("```st\nx\n```\nchanged.\nEXPECTED_PATH: 20, 30, 40, 20") == [20, 30, 40, 20])
check("no path line -> None", parse_path("```st\nx\n```\nonly drilling time") is None)
check("path inside the code block is ignored", parse_path("```st\n// EXPECTED_PATH: 1, 2\n```\nok") is None)
check("typed path wins", decide_path(P, [20, 30, 20], skip_mill, "structure", good)[1] == "user")
check("AI path ignored when structure did not change",
      decide_path(P, None, skip_mill, "logic", good)[:2] == (P, "settings"))
check("AI path used for a structure change (needs confirm)",
      decide_path(P, None, skip_mill, "structure", good)[:2] == (skip_mill, "ai"))
check("AI path with a state that does not exist rejected",
      decide_path(P, None, [20, 30, 555, 20], "structure", good)[1] == "settings")
check("AI path with 900 rejected", decide_path(P, None, [20, 900, 20], "structure", good)[1] == "settings")
check("prompt tells the AI today's path", "20, 30, 35" in build_prompt("m", "c", "r", None, None, P))

# ---------------------------------------------------------------- phase 4: approvals, templates, reviewer
import tempfile  # noqa: E402
import audit  # noqa: E402
audit.AUDIT_FILE = Path(tempfile.mkdtemp()) / "audit.jsonl"      # never the real audit log in tests
import approvals  # noqa: E402
import orchestrator  # noqa: E402
import templates  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    approvals.LOG_FILE = tmp / "approvals.jsonl"
    (tmp / "PLC_PRG_final.st").write_text(good, encoding="utf-8")
    res_ok = {"status": "PASS", "final_code": str(tmp / "PLC_PRG_final.st"), "run_dir": str(tmp),
              "request": "r", "risk": "structure", "path": P}

    def refused(fn, *a, **k):
        try:
            fn(*a, **k)
            return False
        except approvals.ApprovalError:
            return True

    check("approve refused for a FAIL run", refused(approvals.approve, {**res_ok, "status": "FAIL"}))
    check("approve refused: structure change not reviewed", refused(approvals.approve, res_ok))
    check("approve refused: AI path not confirmed",
          refused(approvals.approve, {**res_ok, "path_needs_confirm": True}, reviewed_structure=True))
    check("reject needs a reason", refused(approvals.reject, res_ok, "  "))
    d = approvals.approve(res_ok, reviewed_structure=True)
    check("approve stores the code hash", d["sha256"] == approvals.code_hash(good))
    check("verify accepts the identical code", approvals.verify(tmp, good)["decision"] == "APPROVED")
    check("verify refuses changed code (hash gate)", refused(approvals.verify, tmp, good + " "))
    approvals.reject(res_ok, "changed my mind")
    check("decision log is append-only (2 lines)", len(approvals.LOG_FILE.read_text().splitlines()) == 2)
    check("verify refuses a rejected run", refused(approvals.verify, tmp, good))

check("template placeholders found", templates.placeholders("Stop after {count} pieces, {count}") == ["count"])
check("every template has text", all(t for _, t in templates.TEMPLATES))

class _Fake:
    def __init__(self, text):
        self.text, self.provider, self.model = text, "fake", "m"

_orig = orchestrator.llm.generate
try:
    orchestrator.llm.generate = lambda *a, **k: _Fake('Sure:\n{"verdict": "concern", "notes": ["timer too short"]}')
    rv = orchestrator.review(config.AISettings(), "r", good, good, {}, lambda *_: None)
    check("reviewer JSON parsed", rv["verdict"] == "concern" and rv["notes"] == ["timer too short"])
    orchestrator.llm.generate = lambda *a, **k: _Fake("looks fine to me")
    check("reviewer non-JSON answer -> unclear",
          orchestrator.review(config.AISettings(), "r", good, good, {}, lambda *_: None)["verdict"] == "unclear")
finally:
    orchestrator.llm.generate = _orig

# ---------------------------------------------------------------- phase 5: code & machine
import machine_info  # noqa: E402

st_rows = {r["state"]: r for r in machine_info.state_table(good)}
check("state table: all states", len(st_rows) == 18 and st_rows[60]["what"] == "MILLING", str(list(st_rows)))
check("state table: transitions and outputs",
      st_rows[40]["goes to"] == "50" and st_rows[40]["outputs on"] == "qS1Fwd, qBeltMill" and st_rows[900]["goes to"] == "—")
io = machine_info.io_table(good)
check("I/O table: 9 inputs + 10 outputs",
      [r["direction"] for r in io].count("input") == 9 and [r["direction"] for r in io].count("output") == 10)
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    approvals.LOG_FILE = tmp / "approvals.jsonl"
    run_d = tmp / "run"; run_d.mkdir()
    newcode = good.replace("T#3S;   // drilling", "T#4S;   // drilling")
    (run_d / "PLC_PRG_final.st").write_text(newcode, encoding="utf-8")
    target = tmp / "PLC_PRG.st"; target.write_text(good, encoding="utf-8")
    res4 = {"status": "PASS", "final_code": str(run_d / "PLC_PRG_final.st"), "run_dir": str(run_d),
            "request": "r", "risk": "constants", "path": P}
    check("adopt refused without approval", refused(approvals.adopt, run_d, target, tmp / "bk"))
    approvals.approve(res4)
    (run_d / "PLC_PRG_final.st").write_text(newcode + "// tampered\n", encoding="utf-8")
    check("adopt refused when the code changed after approval", refused(approvals.adopt, run_d, target, tmp / "bk"))
    (run_d / "PLC_PRG_final.st").write_text(newcode, encoding="utf-8")
    bk = approvals.adopt(run_d, target, tmp / "bk")
    check("adopt writes the approved code and a backup",
          target.read_text(encoding="utf-8") == newcode and bk.read_text(encoding="utf-8") == good)

# ---------------------------------------------------------------- phase 6: audit log
with tempfile.TemporaryDirectory() as tmp:
    af = Path(tmp) / "a.jsonl"
    for i in range(3):
        audit.log_event("test", path=af, n=i)
    check("audit chain intact after 3 events", audit.verify(af)[0], audit.verify(af)[1])
    lines = af.read_text(encoding="utf-8").splitlines()
    af.write_text("\n".join([lines[0], lines[1].replace('"n": 1', '"n": 9'), lines[2]]) + "\n", encoding="utf-8")
    check("audit: edited line detected", not audit.verify(af)[0] and "line 3" in audit.verify(af)[1],
          audit.verify(af)[1])
    af.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    check("audit: deleted line detected", not audit.verify(af)[0])
import secrets_store  # noqa: E402
_real_env = secrets_store.ENV_FILE
with tempfile.TemporaryDirectory() as tmp:
    secrets_store.ENV_FILE = Path(tmp) / ".env"
    try:
        secrets_store.set_secret("TEST_API_KEY", "fake-test-value-supersecret-1234", path=secrets_store.ENV_FILE)
    finally:
        secrets_store.ENV_FILE = _real_env
check("audit never contains a key value", "supersecret" not in (audit.AUDIT_FILE.read_text(encoding="utf-8")
                                                                 if audit.AUDIT_FILE.exists() else ""))
check("audit has the approval decisions from the tests",
      any(e["event"] == "decision" for e in audit.read()) and audit.verify()[0])

# ---------------------------------------------------------------- phase 7: deploy gates (CODESYS faked!)
import deploy  # noqa: E402

calls = []
_real_run = deploy._run
deploy._run = lambda job, *a, **k: calls.append(job) or {"status": "OK", "reason": "fake", "verify": "PASS",
                                                          "text": "fake"}
_real_dir, _real_plc = deploy.DEPLOYS_DIR, deploy.PLC_FILE
try:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        approvals.LOG_FILE = tmp / "approvals.jsonl"
        deploy.DEPLOYS_DIR = tmp / "deploys"
        run_d = tmp / "20990101-000000-orch"; run_d.mkdir()
        newcode = good.replace("T#3S;   // drilling", "T#4S;   // drilling")
        (run_d / "PLC_PRG_final.st").write_text(newcode, encoding="utf-8")
        pi = tmp / "Fischertechnik_Pi_Test.project"; pi.write_bytes(b"x")
        eng_t = config.EngineeringSettings(pi_project=str(pi))

        def blocked(fn, *a, **k):
            try:
                fn(*a, **k)
                return False
            except deploy.DeployError:
                return True

        check("deploy refused: not approved", blocked(deploy.deploy, run_d, "yes", eng_t))
        approvals.approve({"status": "PASS", "final_code": str(run_d / "PLC_PRG_final.st"), "run_dir": str(run_d),
                           "request": "r", "risk": "constants", "path": P})
        for word in ("", "Yes", "YES", "y", "yes ", "ok"):
            check(f"deploy refused without exactly 'yes' (typed {word!r})", blocked(deploy.deploy, run_d, word, eng_t))
        check("no CODESYS call so far", calls == [])
        sim_eng = config.EngineeringSettings(pi_project=str(tmp / "Fischertechnik_SIM2.project"))
        (tmp / "Fischertechnik_SIM2.project").write_bytes(b"x")
        check("deploy refused: Pi project setting looks like a SIM project", blocked(deploy.deploy, run_d, "yes", sim_eng))
        (run_d / "PLC_PRG_final.st").write_text(newcode + "// changed\n", encoding="utf-8")
        check("deploy refused: code changed after approval", blocked(deploy.deploy, run_d, "yes", eng_t))
        (run_d / "PLC_PRG_final.st").write_text(newcode, encoding="utf-8")
        check("no CODESYS call before all gates pass", calls == [])
        r = deploy.dry_run(run_d, eng_t, log=lambda *_: None)
        check("dry run job has mode dry-run and the approved hash",
              calls[-1]["mode"] == "dry-run" and calls[-1]["sha256"] == approvals.code_hash(newcode))
        deploy.deploy(run_d, "yes", eng_t, log=lambda *_: None)
        check("deploy with 'yes': mode deploy + Pi project backup",
              calls[-1]["mode"] == "deploy" and any((tmp / "deploys").glob("*-deploy/Fischertechnik_Pi_Test.project")))
        d = next((tmp / "deploys").glob("*-deploy"))
        (d / "pi_PLC_PRG_before.st").write_text(good, encoding="utf-8")
        check("rollback refused without 'yes'", blocked(deploy.rollback, d, "no", eng_t))
        deploy.rollback(d, "yes", eng_t, log=lambda *_: None)
        check("rollback with 'yes' sends the old program", calls[-1]["sha256"] == approvals.code_hash(good))
finally:
    deploy._run, deploy.DEPLOYS_DIR, deploy.PLC_FILE = _real_run, _real_dir, _real_plc

for page in ("app.py", "views/generate.py", "views/simulation.py", "views/code_machine.py", "views/history.py",
             "views/deploy.py", "views/ai_settings.py", "views/engineering.py"):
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
