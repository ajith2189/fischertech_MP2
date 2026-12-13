# AIDA agent – progress

## What is built

| Stage | File | Status |
|---|---|---|
| 1. Generate | `agent/generate.py` | done – "make the drilling time 5 seconds" changed exactly one line |
| 2. Text checks | in `agent/generate.py` | basic (starts with `PROGRAM PLC_PRG`, sections 5 and 6 unchanged) |
| 3. Build | `agent/codesys_build.py` (runs inside CODESYS) | done – 0 errors on generated code |
| 4. Simulate | `agent/codesys_simulate.py` (runs inside CODESYS) | done – scenarios + per-scan trace + safety watch (phase 3, 2026-12-13) |
| Orchestrator (stages 1–4, max 3 tries) | `agent/orchestrator.py` | done – PASS in try 1 (2026-12-13) |
| GUI (stages 1–4) | `agent/app.py` (Streamlit) | done – tested end to end (2026-12-13) |
| 5–6. Deploy to Pi, verify | `agent/deploy.py` + `agent/codesys_deploy.py` | built; dry run on the real Pi project OK; real deploy not yet run (needs the user at the machine) |

## GUI

`agent/app.py`: request box, Run button, live log (refreshes every second), result (PASS / FAIL / STOPPED), table of tries, Gemini's explanation per try, code diff against the current `PLC_PRG`, run folder. "Deploy to Pi" is disabled until stage 5 exists (it will need a typed `yes`).

The agent runs in a background thread, so clicking or reloading the page cannot interrupt a CODESYS run. Only one run at a time (all runs share `agent/work/`).

### How to run

```powershell
cd C:\Users\ajith\UNI\Project_automation\agent
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt        # once (google-genai, streamlit)
streamlit run app.py --server.address localhost
```
Then open http://localhost:8501 (or http://127.0.0.1:8501). `--server.address localhost` keeps the page on this laptop, not on the Wi-Fi. CODESYS must be closed while a run is going.

### Test results (2026-12-13)

- Start page renders without errors; Run with an empty box shows "Type a request first."
- End to end with Streamlit's test tool (`streamlit.testing.v1.AppTest`): request "make the milling time 4 seconds" → **PASS in try 1, 89 s**. Diff shows exactly one line: `cMillTime` `T#3S` → `T#4S`. Simulation: state 60 lasted 4.12 s, cycle 22.3 s.
- Server started on localhost: health check `200 ok`, listening only on 127.0.0.1:8501.

## Orchestrator

`agent/orchestrator.py` runs stages 1–4 for one request, up to 3 tries:
1. **Generate** – Gemini (`GEMINI_MODEL`, default `gemini-3.5-flash`). Errors 429/500/503/504: wait 15 s, retry once, then fallback `gemini-3.8-flash`.
2. **Text checks** – starts with `PROGRAM PLC_PRG`, no `END_PROGRAM`, sections 1, 3, 5, 6 unchanged, unique state numbers in `CASE iState`, no `WHILE`/`REPEAT`. (Undeclared variables are found by the compiler.)
3. **Build** – writes `agent/work/PLC_PRG.st`, runs `codesys_build.py`, filters the known noise (library messages, C139, C351).
4. **Simulate** – runs `codesys_simulate.py`.

A failure in 2, 3 or 4 is sent back to Gemini in the next try, together with its previous code. It stops at once (status `STOPPED`, no tries used) if CODESYS is already open, a CODESYS script takes longer than 180 s, or a result file is missing.

It never touches the Pi project and never overwrites `source_code/src/PLC_PRG.st`. A passing program is saved only as `runs/<time>-orch/PLC_PRG_final.st`. `run(request)` returns a dict, so the GUI can call it.

Run folder: `agent/runs/<time>-orch/` with `request.txt`, `try1/` … (`prompt.txt`, `answer.txt`, `PLC_PRG.st`, `build_result.txt`, `sim_result.txt`), `result.json`, `log.txt`.

### How to run

```powershell
cd C:\Users\ajith\UNI\Project_automation\agent
.\.venv\Scripts\Activate.ps1
python orchestrator.py "make the drilling time 5 seconds"
```

### Test results (2026-12-13)

- Offline: text checks pass for the known-good and the generated code; they catch a changed section 5, a duplicate state number and a `WHILE` loop. The build filter gives no messages for the real 0-error build and passes a real error message through.
- Full run "make the drilling time 5 seconds": **PASS in try 1, 72 s** (Gemini 11 s, build 17 s, simulation 44 s). Gemini changed only `cDrillTime` to `T#5S`; state 90 lasted 5.10 s; cycle 23.3 s. SIM project and `source_code/src/PLC_PRG.st` unchanged (hash).
- **Retry loop test** (test option `--first-code FILE`: try 1 uses the given broken code instead of Gemini; tries 2–3 are normal):
  - A – compile error (state 90 uses undeclared `tDrillX`): build failed with "Identifier 'tDrillX' not defined" → sent to Gemini → **PASS in try 2** (112 s).
  - B – simulation error (state 70 waits for `bLB_Mill` instead of `bLB_Drill`): compiled, simulation stuck 10.19 s in state 70 → 900, `iFaultState=70` → sent to Gemini with the state table → Gemini restored `bLB_Drill` → **PASS in try 2** (163 s).

## Stage 4 – simulation by script

`agent/codesys_simulate.py`:
1. opens `Fischertechnik_SIM.project`, puts `agent/work/PLC_PRG.st` into `PLC_PRG`
2. switches the device to simulation mode and **checks it is on before login** (it must never log in to the real Pi)
3. builds; stops if there are compile errors
4. logs in to the simulation, starts, pulses `PLC_PRG.bStart`, waits for state 20
5. pulses `SIM_MACHINE.bPlacePiece`, reads `PLC_PRG.iState` every 50 ms
6. PASS if the states come in the order 20→30→35→40→50→60→65→70→90→95→96→97→100→110→20 within 60 s and never 900; FAIL otherwise (with `iFaultState` on a fault). A state too short to catch is only a warning.
7. stops, logs out, closes the project **without saving**
8. writes `agent/work/sim_result.txt`: line 1 `SIM=PASS|FAIL`, line 2 `REASON=...`, then the state table

`agent/codesys_sim_test.py` is the smaller first test (login, start, read iState 10 times).

### How to run

CODESYS must be closed. The 3-minute limit kills CODESYS if a hidden dialog hangs it.

```powershell
$p = Start-Process -PassThru -FilePath "C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe" -ArgumentList '--profile="CODESYS V3.5 SP22 Patch 4"', '--noUI', '--runscript="C:\Users\ajith\UNI\Project_automation\agent\codesys_simulate.py"'
if (-not $p.WaitForExit(180000)) { Stop-Process -Id $p.Id -Force; "TIMEOUT - CODESYS killed" }
Get-Content C:\Users\ajith\UNI\Project_automation\agent\work\sim_result.txt
```

### Test results (2026-12-13)

- `codesys_sim_test.py`: simulation on (checked), login, start OK; iState = `INT#0` (idle, before the 30 s start delay). Project file hash unchanged.
- `codesys_simulate.py` with the generated code (drilling time 5 s): **SIM=PASS**, 0 build errors, cycle 23.3 s, no state missed, no 900. Project file hash unchanged.

| State | lasted |
|---|---|
| 20 | 0.58 s |
| 30 | 2.03 s |
| 35 | 1.01 s |
| 40 | 1.02 s |
| 50 | 2.04 s |
| 60 | 3.06 s |
| 65 | 1.85 s |
| 70 | 1.02 s |
| 90 | 5.10 s (drilling, 5 s as requested) |
| 95 | 2.04 s |
| 96 | 0.84 s |
| 97 | 1.01 s |
| 100 | 0.62 s |
| 110 | 1.03 s |

One run (start, build, login, cycle, logout) takes about 1–1.5 minutes.

## Phase 3 – scenarios, per-scan trace, safety watch, timing chart (2026-12-13)

**SIM_MACHINE (SIM project only)** now also
- records `PLC_PRG.iState` and all 10 outputs **on every PLC scan** where something changes (400 entries, time in ms) – nothing can be missed any more;
- counts **safety violations**: slider forward + backward together, slider driven into a pressed end button, any output on in state 900;
- has test controls: `bReset` (remove piece, clear trace and counters), `iStuckInput`/`bStuckValue` (freeze one input I1–I9 = fault injection).

`agent/codesys_update_sim.py` puts `source_code/src/SIM_MACHINE.st` into the SIM project, builds and saves **only with 0 errors** (refuses a *Pi_Test* project). A backup of the SIM project is made first (`agent/work/backup/`).

**Scenarios** (Simulation & tests page, saved in `agent/config.json`), all run in one CODESYS session:

| Scenario | What must happen |
|---|---|
| `normal_1_piece` (cycle) | expected path, never 900 |
| `two_pieces` (cycle, off by default) | the path twice in a row |
| `stop_during_milling` (stop) | `bStop` in state 60 → state 0, all outputs off, no restart for 3 s |
| `drill_sensor_stuck` (fault) | I8 stuck at "beam free" → 900 with `iFaultState = 70` |

Safety violations fail **every** scenario. The expected path is editable (settings, or per run on the Generate page). Results: `work/sim_result.txt` (text, also sent to the AI on failure) and `work/sim_result.json` (trace, for the timing chart). GUI: timing chart (states and outputs over time, hover for times), scenario table, safety column, red alert on a violation.

### Test results
- SIM_MACHINE update: build 0 errors, project saved, backup made.
- Known-good program, 3 default scenarios: **all PASS** (126 s). Normal cycle 21.36 s; stop: 60 → 0 in 0.02 s, outputs off; stuck I8: state 70 for 10.01 s → 900, `iFaultState=70`. SIM project file unchanged.
- `two_pieces`: PASS, two full cycles.
- **Safety watch catches a real bug**: the interlock line `IF bS1Front THEN qS1Fwd := FALSE` removed → FAIL "SAFETY VIOLATION into_end_switch x1" (one 4 ms scan – polling every 50 ms could not see this).
- Full orchestrator run (known-good code, no AI): PASS, 149 s.
- Smoke test: all passed (scenario/path validation, chart segments, all 5 pages render).

## Phase 3b – fixes from "things to know" (2026-12-13)

- **Violation names the right state**: `SIM_MACHINE` remembers the state each PLC scan started in (`iStateRan`). Removed-interlock test now says "caused by a scan in state 40" (before: 50).
- **Expected path proposed by the AI**: the AI is told today's path and, only when it adds/removes/reorders states, writes `EXPECTED_PATH: ...` after its explanation. `orchestrator.decide_path` uses it only if: no path was typed by a person (a typed path always wins), the risk level is `structure`, it starts and ends with 20, has no 900, and every state exists in the code. Otherwise the saved path is used and the reason is logged. A PASS with an AI path is marked "confirm"; the Generate page shows both paths and a **Confirm** button that saves it.
- **Scenarios that need a removed state are SKIPPED** (e.g. "stop during milling" when milling is removed), not failed.
- **Timing chart checked on screen** (headless Edge screenshot): readable; made full page width.
## Phases 4–7 – approve, code & machine, history & audit, deploy (2026-12-13)

**GUI pages** (`streamlit run app.py --server.address localhost`): Generate · Simulation & tests · Code & machine · History & audit · Deploy to Pi · AI settings · Engineering settings.

| Feature | Where | How it is safe |
|---|---|---|
| Request templates | Generate | text only |
| Follow-up on a result | Generate | starts from the generated program; checks and risk still against the current PLC_PRG |
| Reviewer model (optional) | AI settings → 6 | advice only, never blocks or approves |
| Approve / reject | Generate | only PASS runs; structure change needs "I reviewed"; AI-proposed path must be confirmed; stores the **sha256** of the exact tested code |
| State + I/O tables, machine description editor | Code & machine | description is in git |
| Adopt approved program as current PLC_PRG | Code & machine | hash re-checked, backup in `agent/work/backup/` |
| History of all runs | History & audit | read only |
| Audit log | History & audit | `agent/runs/audit.jsonl`, append-only, hash chain (edit/delete detected), never key values |
| Dry run | Deploy | builds in the Pi project, no login, not saved |
| Deploy | Deploy | approved + hash match + checks + no SIM_MACHINE + not the SIM project + simulation mode off + **typed `yes`** (cleared after use); Pi project backup; full download; start; boot application; read-only verify |
| Rollback | Deploy | puts back the PLC_PRG that was on the Pi before a deploy; own typed `yes` |

### Deploy – what happens
1. `deploy.gates()` – approval and hash, code checks, SIM_MACHINE, project name.
2. Copy of the Pi project to `agent/runs/deploys/<time>-deploy/`.
3. `codesys_deploy.py` (inside CODESYS): hash checked again; refuses a project that contains SIM_MACHINE or has simulation mode on; saves the old PLC_PRG (`pi_PLC_PRG_before.st`); replaces, builds (stops on errors); saves the project; `login(OnlineChangeOption.Never)` = full download (program stopped meanwhile); `start()`; `create_boot_application()`; logout (the PLC keeps running).
4. Verify (stage 6), read-only, up to 120 s: PASS = one workpiece back in 20 without 900; NO_PIECE = no workpiece came (watch by hand); FAIL = 900 or not finished.

### Test results
- Smoke test: all passed (approve/verify/adopt gates, audit chain, reviewer parsing, templates, state/I-O tables, deploy gates with CODESYS faked: "Yes", "YES", "y", "yes ", unapproved and changed code all refused; no CODESYS call before every gate passes; all 7 pages render).
- **Dry run on the real Pi project**: 0 errors, 0 warnings, simulation mode off, project file unchanged (hash), old PLC_PRG read back = current tested program.
- Not yet run: real deploy, verify and rollback (need the user at the machine and a typed `yes`).
- **Live AI test of a sequence change** ("Skip milling"): PASS in try 1. AI proposed the new path (without 60/65), risk structure, build 0 errors, normal piece PASS on the new path, stuck drill sensor PASS, stop-during-milling SKIPPED. The AI also removed the unused state 80 (not requested) – shown for human review.
- Gemini is now streamed (default model `gemini-3.8-flash`, fallback `gemini-3.5-flash`, timeout 300 s per piece).
## Open problems

- Warnings C139 / C351 from the build still exist (not blocking).
