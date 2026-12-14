# AIDA Agent – AI-assisted PLC programming for a Fischertechnik machine

Type a change in plain language ("make drilling take 5 seconds"). An AI rewrites the PLC program, the agent checks it, builds it in CODESYS, tests it in a simulated machine, and – only after a person approves and types `yes` – puts it on the real Raspberry Pi.

```
request → AI generates → text checks → CODESYS build → simulation → human approval → deploy to Pi → verify
                 ▲___________ errors go back to the AI (max 3 tries) ___________|
```

## Safety in one paragraph
The AI only proposes. Sections 1, 3, 5, 6 of `PLC_PRG` (inputs, safety, timing, outputs), the device tree, PROFINET and I/O mapping are locked. The simulation project and the real Pi project are separate; the fake machine (`SIM_MACHINE`) never goes to the Pi. Deploy needs an approved program (sha256 hash) **and** a person typing `yes`. Everything is written to a tamper-evident audit log.

## Requirements
- Windows 11, CODESYS V3.5 SP22 Patch 4 (with Scripting and Simulation)
- Python 3.13 (virtual environment in `agent/.venv`)
- A Gemini API key (or a local Ollama model)
- For deploying: Raspberry Pi 4 with CODESYS Control, reachable through the CODESYS Gateway

## Set up
```powershell
cd agent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Start the agent (see below), open **AI settings**, and type your API key there. It is saved to `agent/.env` (git-ignored). Never put a key in code or commit it; `agent/.env.example` shows the format with empty values.

## Run
From the project folder:
```powershell
.\aida
```
Opens http://localhost:8501 (localhost only). **Close CODESYS first**, otherwise the project file is locked.

Command-line run without the GUI: `python agent\orchestrator.py "your request"`

## Test
```powershell
cd agent
.\.venv\Scripts\python.exe tests\smoke_test.py          # offline
.\.venv\Scripts\python.exe tests\smoke_test.py --live   # plus one real AI call
```

## GUI pages
| Page | Use |
|---|---|
| Generate | request → AI → checks → build → simulate → approve |
| Simulation & tests | edit the expected path and scenarios, re-run tests without the AI |
| Code & machine | states, I/O, code, machine description, adopt an approved program |
| History & audit | all runs, approve/reject, tamper-evident audit log |
| Deploy to Pi | dry run, typed-`yes` deploy, rollback (the only page that touches the real machine) |
| AI settings | provider, model, key, retries, fallback, reviewer |
| Engineering settings | CODESYS path, project paths, code checks |

Details of every page and how it works internally: **[docs/USER_MANUAL.md](docs/USER_MANUAL.md)**.

## Repository layout
| Path | What |
|---|---|
| `agent/` | the Python agent (GUI, orchestrator, checks, AI providers, CODESYS scripts) |
| `agent/machine_description.md` | everything the AI knows about the machine |
| `source_code/` | CODESYS projects (real Pi + simulation) and text copies in `src/` |
| `docs/` | user manual and progress notes for the report |
| `project info/` | datasheets, GSDML file |
| `CLAUDE.md` | rules and facts for the Claude Code assistant working on this repo |
| `PROGRESS.md` | development log |

Not in git (stay on your laptop): `agent/.env`, `agent/config.json`, `agent/runs/`, `agent/work/`, `agent/.venv/`.

## Status
Generate, check, build, simulate, approve, audit and the GUI are done and tested (including live Gemini runs). Deploy to the Pi, verify and rollback are built and the dry run on the Pi project passes. **The first real deploy has not been run yet**; it must be done at the machine with a person typing `yes`.
