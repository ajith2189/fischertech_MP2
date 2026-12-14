# AIDA Agent – User Manual

How the agent works, what every page and section is for, and how it talks to the AI and to CODESYS.
Written for someone who knows web development (MERN) but is new to PLCs.

---

## 1. What the agent does (the 2-minute version)

You type a change in normal language ("make drilling take 5 seconds", "stop after 5 parts").
The agent:

1. **Asks the AI** (Gemini by default) to rewrite the machine program (`PLC_PRG`).
2. **Checks the text** of the new program with fixed rules (no forbidden changes).
3. **Builds it** in CODESYS (the PLC programming tool) to find compile errors.
4. **Simulates it** in a fake machine to see whether a workpiece still goes through correctly and nothing unsafe happens.
5. If anything fails, it **sends the errors back to the AI** and tries again (default max 3 tries).
6. When it passes, **a person approves** the exact tested code.
7. Only then, and only after a person types `yes`, it can be **deployed to the real Raspberry Pi** and verified.

Think of it like a CI pipeline: AI writes the change, automated tests run, a human approves, a human-confirmed deploy ships it.

### Words you need
| Word | Meaning |
|---|---|
| **PLC** | The small industrial computer (here a Raspberry Pi 4 running CODESYS Control) that runs the machine. |
| **CODESYS** | The PLC IDE (like VS Code for PLCs). The agent drives it with scripts, with no window (`--noUI`). |
| **PLC_PRG** | The main program. Like `main()`: it runs every 4 ms ("one scan"). |
| **State machine / iState** | The program is a list of numbered steps (20 = idle, 30 = belt moves, …, 900 = fault). `iState` holds the current step. |
| **Section 1–6** | PLC_PRG is split into 6 sections. 1 = read inputs, 3 = safety/watchdog, 5 = timing, 6 = write outputs. These are **locked**; the AI may not change them. |
| **SIM project** | A copy of the project with `SIM_MACHINE`, a fake machine that feeds fake sensor values to the program. Safe to test. |
| **Pi project** | The real project for the real machine. Never contains `SIM_MACHINE`. |
| **Scan** | One execution of the program (every 4 ms). |
| **Expected path** | The list of states one workpiece should visit, e.g. `20, 30, 35, … , 110, 20`. |

---

## 2. Starting and stopping

- Terminal in the project folder: `.\aida` (or double-click `agent\start_agent.bat`).
- Opens http://localhost:8501. Only reachable from this laptop.
- Stop: close the window or press Ctrl+C.
- **CODESYS must be closed** while the agent runs scripts (otherwise the project file is locked; the agent notices this and stops early).

---

## 3. Architecture – what talks to what

```
 Browser (Streamlit GUI, agent/app.py + views/)
        │
        ▼
 orchestrator.py  ── the controller: runs stages 1–4 and the retry loop
   │        │              │                  │
   ▼        ▼              ▼                  ▼
 llm.py   checks.py   run_codesys()      approvals.py / deploy.py / audit.py
 providers/ (text      starts CODESYS.exe     (human gate, deploy, log)
 (Gemini…)   rules)    with a script
                          │
                          ▼
              CODESYS (no window) runs ONE of these scripts:
              codesys_build.py      build only
              codesys_simulate.py   scenarios in the simulation
              codesys_update_sim.py reload SIM_MACHINE into SIM project
              codesys_deploy.py     dry run / deploy / rollback on the Pi
                          │
                          ▼
              work/  (exchange folder: job.json in, *_result.txt/json out)
```

**How Python and CODESYS exchange data.** CODESYS scripts run inside CODESYS with their own old Python (2.7 style). The agent cannot call them like a function, so it uses **files**: it writes the program to `agent/work/PLC_PRG.st` and a `job.json`, starts `CODESYS.exe --noUI --runscript=<script>`, waits, then reads `build_result.txt` / `sim_result.json` / `deploy_result.txt`.

**How the AI is called.** `llm.py` builds a request (system rules + `machine_description.md` + current PLC_PRG + your request + expected path + errors from earlier tries) and hands it to the selected provider adapter in `providers/`. Answers are streamed; the timeout means "no new text for N seconds". Replies are cleaned (code fences and `END_PROGRAM` removed). The agent only trusts the **text** returned; it never lets the AI run anything.

**Where results go.** Every run gets a folder `agent/runs/<time>-orch/` (tries, code, sim results, log, `DECISION.json`). A hash-chained audit log `runs/audit.jsonl` and `runs/approvals.jsonl` record who did what. `runs/` is git-ignored (stays on this laptop).

---

## 4. The pipeline in detail (what happens when you press Run)

| Step | Where | What exactly | Failure → |
|---|---|---|---|
| 0. Preflight | orchestrator | CODESYS not running? files exist? | Run STOPPED, no tries used |
| 1. Generate | AI provider | Prompt = rules + machine description + current code + request + expected path. Answer = full new PLC_PRG, optionally `EXPECTED_PATH:` line | Provider retries / fallback model; if AI is down: STOPPED |
| 2. Checks | `checks.py` (Python, no CODESYS) | Sections 1/3/5/6 unchanged; `GVL_IO` written only in section 6, inputs only read in section 1; banned constructs; unique state numbers; 900 (fault) latches; watchdog, stop and boot-delay kept. Also decides **risk level**: *constants* (numbers only), *logic*, *structure* (states added/removed) | Error text goes back to the AI (try used) |
| 3. Build | `codesys_build.py` in CODESYS | Opens SIM project, replaces PLC_PRG, builds, reads "Compile complete -- N errors, M warnings". Closes **without saving** | Compiler errors go back to AI |
| 4. Simulate | `codesys_simulate.py` in CODESYS | Logs in to the CODESYS simulation, runs each enabled scenario, reads `SIM_MACHINE`'s per-scan trace | Failures go back to AI |
| 5. Review (optional) | second AI | Reads request + diff, answers ok / concern. **Advice only** | – |
| 6. Result | orchestrator | PASS or FAIL after max tries. Saved in `runs/` | – |

### How the simulation works internally
- `SIM_MACHINE` (a second program, called before PLC_PRG) pretends to be the machine: when PLC_PRG switches the belt on, it makes the "workpiece at drill" sensor go true after some seconds, and so on.
- **Every scan** it records `iState` and the output bits when something changes (400 entries with milliseconds). That's the **trace**: the agent can see the exact path and timing, not just "it ended OK".
- **Safety watch** counters: both directions on at once; driving into a pressed end switch; outputs on in fault state 900. Any violation fails the test and the message names the state that caused it.
- **Scenarios** are fault-injection tests: normal piece, stop pressed during milling, a sensor stuck (via `iStuckInput`), two pieces. A scenario whose needed state doesn't exist in the new program is **SKIPPED**, not failed.
- The machine is reset between scenarios (`bReset`).

### Expected path and confirmation
The expected path is what the test compares against. Priority: your per-run path → the AI's `EXPECTED_PATH:` proposal (used only if the change is *structure*, valid, and all its states exist) → saved default. An **AI-proposed** path must be **confirmed by you** before it is saved: otherwise the AI could "pass" a test by redefining the test.

---

## 5. Page by page

Sidebar navigation has 7 pages.

### 5.1 🛠 Generate – the main page
Purpose: make a change and watch it being tested. Touches only the SIM project, never the Pi.

| Section | What it is / why it exists |
|---|---|
| **Start from a template** (expander) | Ready-made requests (change drilling time, milling time, timeout, stop after N pieces, skip milling/drilling, exit run). Pick one, fill the blanks, "Use this template" copies the text into the request box. Why: precise requests give better AI results. |
| **What should the machine do differently?** | Your request in plain English. |
| **Expected state path and tests for this run** (expander) | Override the path for this run only (e.g. after "skip milling"). Also lists which scenarios will run (set on page 2). |
| **Run** button | Starts a background job (the page can be left and returned to). Disabled while another job runs. Takes ~2–4 min per try (mostly AI waiting time). CODESYS must be closed. |
| **Live log / tries table** | Each try: AI answer time, text checks, build errors/warnings, simulation result. |
| **Expected path note** | Shows which path was used and where it came from (settings / you / AI). If the AI proposed it: **Confirm** button appears. |
| **Warnings** | Text-check warnings; *new* compiler warnings (compared with the 6 known ones). |
| **What the AI says it changed** (per try) | The AI's own explanation. Compare with the diff: it can omit things. |
| **Simulation of try N** | Table of scenarios (PASS/FAIL/SKIPPED, safety column), a timing chart picker (state vs time, output bars) and the state table. Why charts: you can see *when* things happen, not just that they do. |
| **Code changes** | Line diff against the current PLC_PRG. **Read this.** It is the real change. |
| **Reviewer opinion** | Second-AI comment if enabled in AI settings. |
| **Decision** | Only for PASSed runs: tick "I reviewed the changed states and transitions" (required for structure changes), add a comment, **Approve** or **Reject**. Approval stores the sha256 hash of the exact code. Any later edit changes the hash and breaks approval. |
| **Refine this result** (expander) | A follow-up request that starts from the generated program instead of the current one ("also make the belt slower"). An unconfirmed AI path is not carried over. |
| Pointer to Deploy page | Approved code is shipped from page 5. |

### 5.2 🧪 Simulation & tests – test without the AI
Purpose: re-run or change the tests without spending AI calls.

1. **Expected state path** – the default path for one workpiece. Must start and end with 20, must not contain 900.
2. **Test scenarios** – editable table: name, type (`cycle` = run one piece, `stop` = press stop at a given state, `fault` = freeze a sensor input), enabled, parameters (e.g. stop at 60; input 8, fault state 70). Save / Reset to defaults. Defaults: normal 1 piece, two pieces (off), stop during milling, drill sensor stuck.
3. **Run the tests** – choose which program: the current PLC_PRG or the last generated one. ~40 s per scenario. Results appear with the same chart/table viewer as Generate.
Why it exists: after changing the machine program by hand, or the SIM_MACHINE, you can check everything still passes.

### 5.3 📄 Code & machine – what the AI sees
Tabs:
- **States** – table built from the current code: state number, what it does, next states. Quick overview of the machine.
- **I/O** – input and output list (sensors, motors, valves) with the GVL_IO names. Sections 1 and 6 are locked.
- **Code** – the current tested PLC_PRG text.
- **Machine description** – the Markdown file sent to the AI with **every** request. Edit and save with a diff preview. *If this is out of date the AI will make wrong assumptions*; update it whenever the program really changes.
- **Adopt approved** – make an approved program the new "current" PLC_PRG (`source_code/src/PLC_PRG.st`), after a diff and a tick box. The next requests will be based on it. (This changes the text copy only. The real machine changes through Deploy.)

### 5.4 📜 History & audit – the record
- **Runs tab** – table of all runs with filter/search. "Open run" shows the same detail as Generate (path confirm, review, decision, simulation, diff, log). Runs started from the command line (`python orchestrator.py "..."`) can be approved here too.
- **Audit log tab** – every run start/end, tests, approval, rejection, setting change, key saved/removed (name only), deploy, rollback. Each line contains the hash of the previous line, so editing or deleting a line is detected: the **chain check** shows OK or BROKEN. Download as CSV for the report.

### 5.5 🚀 Deploy to Pi – the only page that touches the real machine
Warning banner: the machine has moving sliders.

1. **Choose an approved program** – only approved code appears. Status of the gates (approval present, hash matches, text checks pass, no `SIM_MACHINE` in the code, Pi project path valid and not a SIM project).
2. **Dry run** (recommended first) – opens the Pi project, inserts the code, builds, closes **without saving**. No login to the PLC, nothing sent. Result `DRYRUN_OK` with error/warning counts; also checks the project file wasn't altered.
3. **Deploy** – type exactly `yes`, then the button: backs up the Pi project and the old PLC_PRG → replaces PLC_PRG → builds → saves → logs in with a full download (program stopped meanwhile) → **starts** → creates the **boot application** (so it also starts after power-off) → read-only watching of one piece (state must return to 20 with no 900) → logs out; PLC keeps running. Verdict: PASS / NO_PIECE (no workpiece came, can't verify) / FAIL.
4. **Rollback** – pick an earlier deploy and put back the PLC_PRG that was on the Pi *before* it. Needs its own typed `yes`.
Safety: the typed word is never remembered between uses; the scripts refuse a project with "sim" in its name, a hash mismatch, or code containing SIM_MACHINE; nobody should have their hands in the machine; CODESYS must be closed.

### 5.6 🤖 AI settings
1. **Provider** – Gemini (default), Claude, OpenAI, Ollama (local). Shows whether the Python package is installed and whether a key is stored. **Set a new key**: type once, saved to `agent/.env` (git-ignored, current-user-only permissions) and shown masked afterwards. Remove key button. Claude/OpenAI packages are intentionally not installed.
2. **Model** – "Load models" asks the provider which models your key can use, or type a name. Default `gemini-3.8-flash`.
3. **Parameters** – temperature (optional), max output tokens, request timeout (no new text for N s), retries on 429/5xx/timeout, first retry wait, max tries per request (generate→check→build→simulate), provider-specific: Gemini thinking level, Claude effort, Ollama context.
4. **Fallback** – a second model used if the main one fails (default `gemini-3.5-flash`).
5. **Extra instructions** – your own lines added to the fixed system rules. They can never override the locked sections or the safety checks.
6. **Reviewer** – optional second model giving "ok/concern" after a PASS. Advice only; it cannot approve.
Settings are stored in `agent/config.json` (git-ignored).

### 5.7 ⚙ Engineering settings
1. **CODESYS** – path to `CODESYS.exe`, profile name, "stop a script after N seconds".
2. **Projects** – SIM project path and Pi project path (the file-exists indicator shows whether they are found).
3. **Code checks** – switches for the text rules (which are warnings vs errors).
4. **Compiler warnings** – whether a *new* warning fails the try (the 6 known ones are always ignored).
5. **Machine** – task cycle time (information only, set in CODESYS).
Expander "Safety rules that no setting can change": list of hard rules (locked sections, no SIM code in the Pi project, typed `yes`).

---

## 6. Typical workflows

**A. Small change (e.g. drilling 3 s → 5 s)**
Generate → template "Drilling time" → Run → read diff and simulation → Approve → Deploy page: dry run → deploy with `yes`.

**B. Structure change (e.g. skip milling)**
Generate → Run → the AI proposes a new path, so **Confirm** it only if it matches what you want → check which states were removed (the AI may remove extra ones) → tick "I reviewed" → Approve.

**C. Only re-test**
Simulation & tests → choose program → Run tests.

**D. Fix a run that FAILED**
History → open run → read the log and the last error → improve the request and run again, or use *Refine*.

**E. Before the first real deploy**
Close CODESYS, check the machine area is free, Dry run first, then Deploy while you stand at the machine; check the verdict, and keep the rollback point.

---

## 7. Safety model (why it is built this way)

1. The AI **proposes**, a person **decides**. No code reaches the Pi without approval + typed `yes`.
2. Locked sections: the AI can't touch input reading, safety/watchdog, timing, or output writing.
3. The simulation proves behaviour (path, timing, safety counters, faults), not only that it compiles.
4. Test and machine are separate: `SIM_MACHINE` exists only in the SIM project; deploy scripts refuse anything with it.
5. Approval is tied to a hash of the exact code; the audit log is tamper-evident.
6. Keys are only in `agent/.env`, never in logs, git or the UI.
7. Everything that can go wrong with the AI (down, slow, wrong) leads to a stopped or failed run, never to a deploy.

---

## 8. Files you may need

| File | Purpose |
|---|---|
| `aida.cmd`, `agent/start_agent.bat` | start the agent |
| `agent/app.py`, `agent/views/` | GUI pages |
| `agent/orchestrator.py` | pipeline controller (also usable from CLI: `python orchestrator.py "request"`) |
| `agent/machine_description.md` | what the AI knows about the machine |
| `agent/config.json`, `agent/.env` | settings, keys (git-ignored) |
| `agent/runs/` | all runs, audit log, approvals, deploy backups (git-ignored; back it up yourself) |
| `source_code/src/PLC_PRG.st` | current tested program (text copy) |
| `source_code/src/SIM_MACHINE.st` | fake machine |
| `agent/tests/smoke_test.py` | offline self-test (run before each commit) |
| `PROGRESS.md`, `docs/agent_progress.md` | development log for the report |

## 9. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Run STOPPED immediately: CODESYS running | Close all CODESYS windows (check Task Manager). |
| STOPPED: AI unavailable / timeout | Gemini overloaded; try later or raise the timeout in AI settings. No tries are used. |
| WinError 10013 from Python | A firewall rule (teammate's `AIDA-Phase1-Ajith-0-*`) blocks Python. Don't delete the rule; tell your supervisor/teammate. |
| Many "Library Manager: Error: #System_Visu…" lines | Harmless; visualization libraries not used. |
| Scenario SKIPPED | The state it needs doesn't exist in the new program (e.g. milling removed). Expected. |
| Approve button disabled | The run didn't PASS, path not confirmed, or the "I reviewed" tick missing for a structure change. |
| Deploy button disabled | Gate not satisfied (not approved / hash changed / wrong project) or `yes` not typed exactly. |
