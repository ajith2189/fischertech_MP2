# CLAUDE.md – AIDA agent project (Ajith's laptop)

Read this first. It tells you what the project is, where things are and what you must never do.

## Goal

A person types a request ("stop the machine after 5 parts"). The agent:
1. **Generate** – sends the request, `agent/machine_description.md`, the current `PLC_PRG` and the expected state path to the AI (Gemini by default; provider/model chosen on the AI settings page) and gets a new `PLC_PRG` back (plus `EXPECTED_PATH:` if it changed the state sequence).
2. **Check** – `agent/checks.py`: locked sections 1/3/5/6 unchanged, GVL_IO written only in section 6, inputs only in section 1, banned constructs, unique states, 900 latches, watchdog/stop/boot delay kept; risk level (constants / logic / structure).
3. **Build** – CODESYS Scripting opens the SIM project, replaces `PLC_PRG`, builds, reads the compiler messages. Errors go back to Gemini (max 3 tries).
4. **Simulate** – logs in to the CODESYS simulation and runs the test scenarios (normal piece, stop during milling, stuck sensor, …). `SIM_MACHINE` records every PLC scan and counts safety violations. Failures go back to the AI.
5. **Approve** – a person approves the exact tested code (sha256 stored). **Deploy** – only for approved code and only after a person types `yes` in the GUI: opens the real Pi project, inserts the same `PLC_PRG`, builds, logs in to the Pi, downloads, starts, creates the boot application.
6. **Verify** – watches the real machine for one piece (iState returns to 20, no 900).
7. **Report** – everything is saved in `agent/runs/<timestamp>/`.
8. **GUI** – a Streamlit app (`agent/app.py`, localhost only) with 7 pages: Generate, Simulation & tests, Code & machine, History & audit, Deploy to Pi, AI settings, Engineering settings.

## Where things are

| Path | What |
|---|---|
| `agent/` | Python agent. venv in `agent/.venv` (Python 3.13). Activate: `.\.venv\Scripts\Activate.ps1` |
| `agent/machine_description.md` | Everything the AI knows about the machine. Keep it in sync with the program. |
| `agent/gemini_test.py` | Working Gemini connection test |
| `agent/generate.py` | Stage 1 (generate + text checks + run log). Works. |
| `agent/runs/` | One folder per run (`<time>-orch/`: tries, results, DECISION.json), `audit.jsonl`, `approvals.jsonl`, `deploys/` with backups (git-ignored) |
| `agent/codesys_build.py` | Stage 3, runs INSIDE CODESYS: reads `agent/work/PLC_PRG.st`, replaces PLC_PRG in the SIM project, builds, writes `agent/work/build_result.txt` (first line `ERRORS=<n>`), closes WITHOUT saving. Works. |
| `agent/codesys_build_test.py` | First scripting test (open + build only) |
| `agent/codesys_simulate.py` | Stage 4, runs INSIDE CODESYS: scenarios from `work/job.json`, results from SIM_MACHINE's per-scan trace → `work/sim_result.txt` + `.json`. Closes WITHOUT saving. |
| `agent/codesys_update_sim.py` | Loads `source_code/src/SIM_MACHINE.st` into the SIM project and SAVES it (only with 0 build errors; back up the project first). |
| `agent/codesys_deploy.py` | Stages 5–6, runs INSIDE CODESYS: dry-run or deploy to the Pi (started only by `deploy.py`). |
| `agent/orchestrator.py` | Stages 1–4 with the retry loop; `python orchestrator.py "<request>"` |
| `agent/checks.py`, `approvals.py`, `audit.py`, `deploy.py` | Code checks, approve/reject (hash gate), append-only audit log (`runs/audit.jsonl`), deploy gates + rollback |
| `agent/llm.py`, `agent/providers/` | AI provider layer (Gemini, Claude, OpenAI, Ollama adapters; retries + fallback) |
| `agent/config.py`, `agent/config.json` | Settings (AI, engineering, simulation); `config.json` is git-ignored |
| `agent/.env` | API keys typed in the GUI (git-ignored, current-user-only permissions). `.env.example` has empty placeholders. |
| `agent/tests/smoke_test.py` | Offline test of everything (`--live` adds one real AI call). Run before each commit. |
| `agent/work/` | Exchange folder between Python and CODESYS scripts (git-ignored) |
| `source_code/Fischertechnik_Pi_Test.project` | **REAL** project for the Raspberry Pi. Never add SIM_MACHINE here. |
| `source_code/Fischertechnik_SIM.project` | Simulation copy. Contains `SIM_MACHINE` (called before `PLC_PRG` in MainTask). |
| `source_code/src/PLC_PRG.st` | Text copy of the current, tested `PLC_PRG` (declarations + code) |
| `source_code/src/SIM_MACHINE.st` | Fake machine (plant model) for simulation |
| `project info/` | Datasheets, GSDML file |

## System facts

- Windows 11, PowerShell 5.1. User account `ajith` (Microsoft account, administrator).
- CODESYS V3.5 SP22 Patch 4 (3.5.22.40), CODESYS Scripting 4.2, Trace 4.4, Simulation available.
- Start a CODESYS script like this (CODESYS must be closed, otherwise the project is locked):
  `Start-Process -Wait -FilePath "C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe" -ArgumentList '--profile="CODESYS V3.5 SP22 Patch 4"', '--noUI', '--runscript="<full path to script>"'`
- CODESYS scripts run in CODESYS's own Python (write Python-2.7-compatible code, `from __future__ import print_function`). `projects` and `system` are built-in globals. Python files in `agent/` that use the venv are separate.
- In `--noUI` mode, CODESYS prints many "Library Manager: Error: Could not open library '#System_Visu…'" lines. They are harmless (visualization libraries, not used). Do not treat them as build errors.
- Message objects from `system.get_messages()` have no usable severity. Detect the build result by parsing the line `Compile complete -- N errors, M warnings`.
- The build shows 6 warnings C139 "The code 'GVL_IO.byBK_Out;' has no effect" (source not yet located) and C351 "attribute symbol unknown". Both existed before the agent; not blocking.
- PLC: Raspberry Pi 4, CODESYS Control for Raspberry Pi 64 SL, hostname `mp2`, reached over Wi-Fi via the CODESYS Gateway (localhost:1217). Task: cyclic, 4 ms.
- Gemini: key in `agent/.env` or env var `GEMINI_API_KEY`. Default model `gemini-3.8-flash`, fallback `gemini-3.5-flash` (3.5 is retired/rerouted and often 503 "high demand"; `gemini-2.5-flash` is not available to new users). Requests are streamed (timeout = wait for the next piece, default 300 s). A generate call takes 50 s to several minutes; on bad days Gemini can be unavailable for a long time – the run then stops with STOPPED (no tries used).
- Gemini answers often add `END_PROGRAM` and ``` fences: strip them.
- A teammate's AIDA setup created firewall rules `AIDA-Phase1-Ajith-0-*` that can block Python network access. Do not delete them; if network calls from Python fail with WinError 10013, tell the user.

## Status (2026-12-13)

| Stage | Status |
|---|---|
| 1. Generate | done (provider layer, retries + fallback, streamed Gemini) |
| 2. Checks | done (`checks.py`, risk level) |
| 3. Build by script | done, 0 errors; only the exact known warnings are ignored |
| 4. Simulate | done: scenarios, per-scan trace, safety watch, timing chart; AI-proposed path needs confirmation |
| Orchestrator (retry loop, max tries from settings) | done, tested (compile and simulation failures fixed by the AI in try 2) |
| GUI (7 pages) | done |
| Approve / adopt / audit log / history | done |
| 5–6. Deploy to Pi + verify + rollback | built; **dry run on the Pi project OK**; real deploy never run yet – only with the user at the machine typing `yes` |

Progress log: `PROGRESS.md` (per phase) and `docs/agent_progress.md` (for the report).
Git tags: `v0.5-known-good` = tested PLC_PRG.st.

## Rules – never break these

1. **Never download to the real Pi, start it, or create a boot application without the user typing an explicit yes** in that moment. The machine has moving sliders.
2. Never put `SIM_MACHINE` or any code that writes `GVL_IO` inputs into the real Pi project. Never run `codesys_update_sim.py` or the simulation against the Pi project.
3. Never let generated code change sections 1, 3, 5, 6 of `PLC_PRG`, the device tree, PROFINET, I/O mapping or `GVL_IO`.
4. Never hard-code, print, log or commit an API key. Keys the user types in the GUI are stored only by the app in git-ignored `agent/.env` (current-user-only permissions) and shown masked; Claude never writes, reads out or copies key values itself. `.venv/`, `runs/`, `config.json` and `.env` stay out of git unless the user asks.
5. Do not delete the teammate's files, firewall rules, SSH key or Tailscale settings.
6. Before running any command that changes the system (firewall, services, installs), say what it does and ask.

## How to work with the user

- The user is a MERN web developer, new to PLCs and Python tooling. Explain briefly: **what** you are doing and **why**, in simple words.
- Work in small steps. After each step, say what was done and what to test.
- Commit after each working step with a clear message.
- Keep `docs/agent_progress.md` up to date: what is built, how to run it, test results, open problems. This is used for the project report.
