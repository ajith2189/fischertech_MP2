"""
deploy.py - stages 5 + 6 from Python: gates, backup, then codesys_deploy.py inside CODESYS.

SAFETY (CLAUDE.md rule 1): a real deploy or rollback happens ONLY when a person has typed exactly
"yes" for THIS action in the GUI. The typed text is passed in and checked here; nothing in the
agent ever fills it in. A dry-run (build in the Pi project, no download, no save) needs no "yes".

Gates for deploy: run APPROVED + code hash matches (approvals.verify) + code checks pass against the
current PLC_PRG + no SIM_MACHINE in the code + Pi project is not the SIM project. codesys_deploy.py
checks the hash, SIM_MACHINE and simulation mode again inside CODESYS.
"""

import datetime
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import approvals
import audit
import checks
from config import EngineeringSettings
from generate import PLC_FILE, RUNS_DIR

AGENT_DIR = Path(__file__).resolve().parent
WORK_DIR = AGENT_DIR / "work"
DEPLOY_SCRIPT = AGENT_DIR / "codesys_deploy.py"
JOB_FILE = WORK_DIR / "deploy_job.json"
RESULT_FILE = WORK_DIR / "deploy_result.txt"
DEPLOYS_DIR = RUNS_DIR / "deploys"
CONFIRM_WORD = "yes"


class DeployError(Exception):
    pass


def gates(run_dir: Path, eng: EngineeringSettings) -> tuple[str, dict]:
    """All checks before any CODESYS start. Returns (code, approval). Raises DeployError."""
    code_file = run_dir / "PLC_PRG_final.st"
    if not code_file.exists():
        raise DeployError("This run has no final (passed) program.")
    code = code_file.read_text(encoding="utf-8")
    try:
        dec = approvals.verify(run_dir, code)
    except approvals.ApprovalError as e:
        raise DeployError(str(e)) from None
    problems = [x.message for x in checks.errors(checks.run_checks(PLC_FILE.read_text(encoding="utf-8"), code))]
    if problems:
        raise DeployError("Code checks fail against the current PLC_PRG: " + "; ".join(problems))
    if "SIM_MACHINE" in code:
        raise DeployError("The code mentions SIM_MACHINE.")
    pi = Path(eng.pi_project)
    if not pi.exists():
        raise DeployError(f"Pi project not found: {pi}")
    if pi.resolve() == Path(eng.sim_project).resolve() or "sim" in pi.name.lower():
        raise DeployError("The Pi project setting points at the SIM project.")
    return code, dec


def _codesys_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq CODESYS.exe"], capture_output=True, text=True).stdout
    return "CODESYS.exe" in out


def _run(job: dict, eng: EngineeringSettings, log, timeout_s: int) -> dict:
    if _codesys_running():
        raise DeployError("CODESYS is open. Close it first (the project would be locked).")
    WORK_DIR.mkdir(exist_ok=True)
    JOB_FILE.write_text(json.dumps(job), encoding="utf-8")
    if RESULT_FILE.exists():
        RESULT_FILE.unlink()
    cmd = f'"{eng.codesys_exe}" --profile="{eng.codesys_profile}" --noUI --runscript="{DEPLOY_SCRIPT}"'
    t0 = time.time()
    try:
        subprocess.run(cmd, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        raise DeployError(f"CODESYS did not finish within {timeout_s} s and was stopped. "
                          "Check the PLC state by hand in CODESYS.") from None
    log(f"  codesys_deploy.py finished in {time.time() - t0:.0f} s")
    if not RESULT_FILE.exists():
        raise DeployError("codesys_deploy.py wrote no result file.")
    text = RESULT_FILE.read_text(encoding="utf-8")
    get = lambda k: (re.search(rf"^{k}=(.*)$", text, re.M) or [None, ""])[1]  # noqa: E731
    return {"status": get("DEPLOY"), "reason": get("REASON"), "verify": get("VERIFY"), "text": text}


def _new_deploy_dir(kind: str) -> Path:
    d = DEPLOYS_DIR / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{kind}"
    d.mkdir(parents=True)
    return d


def dry_run(run_dir: str | Path, eng: EngineeringSettings, log=print) -> dict:
    """Build the approved code in the Pi project. No login, no download, project not saved."""
    run_dir = Path(run_dir)
    code, dec = gates(run_dir, eng)
    d = _new_deploy_dir("dryrun")
    (d / "PLC_PRG.st").write_text(code, encoding="utf-8")
    log("Dry run: build in the Pi project (no download, not saved) ...")
    res = _run({"mode": "dry-run", "pi_project": eng.pi_project, "code_file": str(d / "PLC_PRG.st"),
                "sha256": dec["sha256"], "backup_file": str(d / "pi_PLC_PRG_before.st")},
               eng, log, eng.codesys_timeout_s)
    audit.log_event("deploy_dryrun", run=run_dir.name, sha256=dec["sha256"], status=res["status"],
                    reason=res["reason"][:300])
    (d / "result.txt").write_text(res["text"], encoding="utf-8")
    return res


def deploy(run_dir: str | Path, typed: str, eng: EngineeringSettings, log=print, verify_s: int = 120) -> dict:
    """REAL deploy to the Pi. typed must be exactly 'yes', typed by a person for this deploy."""
    run_dir = Path(run_dir)
    if typed != CONFIRM_WORD:
        raise DeployError(f"Not confirmed: type exactly '{CONFIRM_WORD}'.")
    code, dec = gates(run_dir, eng)
    d = _new_deploy_dir("deploy")
    (d / "PLC_PRG.st").write_text(code, encoding="utf-8")
    shutil.copy2(eng.pi_project, d / Path(eng.pi_project).name)          # project backup (rollback)
    audit.log_event("deploy_start", run=run_dir.name, sha256=dec["sha256"], deploy_dir=d.name,
                    confirmed_by_typed_yes=True)
    log(f"Deploy to the Pi: backup in {d} ...")
    res = _run({"mode": "deploy", "pi_project": eng.pi_project, "code_file": str(d / "PLC_PRG.st"),
                "sha256": dec["sha256"], "backup_file": str(d / "pi_PLC_PRG_before.st"),
                "verify_s": verify_s}, eng, log, eng.codesys_timeout_s + verify_s)
    (d / "result.txt").write_text(res["text"], encoding="utf-8")
    (d / "deploy.json").write_text(json.dumps({"run": run_dir.name, "sha256": dec["sha256"], **{
        k: res[k] for k in ("status", "reason", "verify")}}, indent=2), encoding="utf-8")
    audit.log_event("deploy_end", run=run_dir.name, deploy_dir=d.name, status=res["status"],
                    verify=res["verify"], reason=res["reason"][:300])
    return res


def rollback_points() -> list[dict]:
    """Earlier deploys whose 'before' PLC_PRG was saved: [{dir, time, code_file}] newest first."""
    out = []
    for d in sorted(DEPLOYS_DIR.glob("*-deploy"), reverse=True):
        before = d / "pi_PLC_PRG_before.st"
        if before.exists() and before.stat().st_size > 0:
            out.append({"dir": d, "name": d.name, "code_file": before})
    return out


def rollback(deploy_dir: str | Path, typed: str, eng: EngineeringSettings, log=print, verify_s: int = 120) -> dict:
    """Put back the PLC_PRG that was in the Pi project before deploy_dir. Needs its own typed 'yes'."""
    deploy_dir = Path(deploy_dir)
    if typed != CONFIRM_WORD:
        raise DeployError(f"Not confirmed: type exactly '{CONFIRM_WORD}'.")
    before = deploy_dir / "pi_PLC_PRG_before.st"
    if not before.exists():
        raise DeployError("No saved 'before' program in this deploy.")
    code = before.read_text(encoding="utf-8")
    if "SIM_MACHINE" in code:
        raise DeployError("The saved program mentions SIM_MACHINE.")
    sha = approvals.code_hash(code)
    d = _new_deploy_dir("rollback")
    (d / "PLC_PRG.st").write_text(code, encoding="utf-8")
    shutil.copy2(eng.pi_project, d / Path(eng.pi_project).name)
    audit.log_event("rollback_start", from_deploy=deploy_dir.name, sha256=sha, confirmed_by_typed_yes=True)
    log(f"Rollback to the program before {deploy_dir.name} ...")
    res = _run({"mode": "deploy", "pi_project": eng.pi_project, "code_file": str(d / "PLC_PRG.st"),
                "sha256": sha, "backup_file": str(d / "pi_PLC_PRG_before.st"), "verify_s": verify_s},
               eng, log, eng.codesys_timeout_s + verify_s)
    (d / "result.txt").write_text(res["text"], encoding="utf-8")
    audit.log_event("rollback_end", deploy_dir=d.name, status=res["status"], verify=res["verify"],
                    reason=res["reason"][:300])
    return res
