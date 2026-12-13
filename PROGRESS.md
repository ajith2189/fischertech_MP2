# PROGRESS

Short log per phase. Details: `docs/agent_progress.md` (how to run, test results), plan: `docs/agent_feature_plan.md`, research: `docs/RESEARCH.md`.

## Phase 1 – AI provider layer + AI settings (2026-12-13) ✅

**Done**
- `agent/providers/`: common interface (`base.py`: `complete`, `stream`, `list_models`, `test_connection`, one `LLMError` with kinds + hints), auto-discovered adapters: `gemini.py`, `claude.py`, `openai_provider.py`, `ollama.py`. New provider = one file with `@register`.
- `agent/llm.py`: retries (backoff + jitter, Retry-After) in one place, fallback provider/model.
- `agent/config.py` + `agent/config.json` (git-ignored): validated settings (pydantic).
- `agent/secrets_store.py`: keys in `agent/.env` (git-ignored, ACL current user only), masked display, `.env.example`.
- GUI: navigation (`app.py`), pages `views/generate.py`, `views/ai_settings.py` (provider, live model list or typed name, key/base URL, temperature, tokens, timeout, retries, max tries, Claude effort, Ollama num_ctx, fallback, extra instructions, test connection).
- Orchestrator uses the provider layer; prompt-injection guard; records provider/model really used + tokens.
- Research fixes: localhost binding, Gemini rerouting, temperature handling, Ollama `num_ctx`.
- `agent/tests/smoke_test.py` (30 checks, no install needed).

**Tests**
- Smoke test: all passed, incl. live: `gemini-3.5-flash` 503 ×3 → retries 10 s, 17 s → fallback `gemini-3.8-flash` answered.
- Full run "make the drilling time 4 seconds": PASS in try 1 (build 0 errors, simulation full cycle 22.3 s).

**Open**
- `anthropic` and `openai` packages not installed (waiting for user's OK) – adapters written but untested against the real APIs.
- `gemini-3.5-flash` is retired/rerouted and often 503 → consider changing the default model in AI settings (e.g. `gemini-3.8-flash` or `gemini-4-hydrogen`).

**Next:** Phase 2 – engineering settings page + stricter static checks (R8) + risk level.

## Phase 2 – Engineering settings + stricter checks + risk level (2026-12-13) ✅

**Done**
- `agent/checks.py`: findings with severity. Core (always on): locked sections 1/3/5/6, start/END_PROGRAM, **GVL_IO written only in section 6**, **inputs written only in section 1**, banned constructs (POINTER/REFERENCE/ADR/__NEW/Sys* libraries/VAR_GLOBAL/VAR_INPUT/OUTPUT/WHILE/REPEAT/JMP), unique states, **state 900 latches**, watchdog present, bStop/bManual clear bAuto, boot delay kept. Optional: every state has an exit; unreachable-state warning.
- **Risk level** per version: constants / logic / structure (+ reasons) and a code hash (for the later deploy gate R11).
- Build: exact **known-warnings list**; any other message after a 0-error build = NEW warning (optionally fails the try).
- `config.EngineeringSettings` (validated; **SIM project can never be the Pi project**); page `views/engineering.py` (CODESYS path/profile/timeout, projects with found/not-found, check toggles, known warnings, safety rules shown).
- CODESYS scripts read the SIM project from `work/job.json` and **refuse a project named *Pi_Test***.
- Generate page shows risk, check warnings, new compiler warnings.

**Tests**
- Smoke test: all passed (+ one broken program per new rule, risk levels, path guard, new-warning detection, engineering page renders).
- CODESYS integration (known-good code, no AI): checks passed (warning: state 80 unreachable – known), build 0 errors, **no new warnings** on the real output, simulation PASS 21.2 s.

**Open**
- **Decision 2026-12-13: `anthropic` and `openai` are NOT installed (user said no).** The Claude and OpenAI adapters stay in the code but are untested; the AI settings page shows them as "package not installed". Gemini (and Ollama, no package needed) are the usable providers.
- Default Gemini model is rerouted/overloaded (consider `gemini-3.8-flash`).

**Next:** Phase 3 – per-scan trace in SIM_MACHINE (R9), expected-path editor/proposal, fault scenarios + safety-violation report (R10), timing chart. Needs a change to `SIM_MACHINE` in the SIM project (never the Pi project).

## Phase 3 – Simulation scenarios, per-scan trace, safety watch, timing chart (2026-12-13) ✅

**Done**
- `SIM_MACHINE` (SIM project only): per-scan trace of iState + outputs, safety-violation counters (both directions, into end button, outputs in 900), reset and stuck-input fault injection. Loaded with `codesys_update_sim.py` (saves only with 0 build errors; backup first).
- `codesys_simulate.py`: runs all enabled scenarios in one session (cycle / stop / fault), judges them from the trace, writes `sim_result.json`.
- Settings: expected path + scenarios (validated). New page **Simulation & tests** (edit path and scenarios, run tests on the current or last generated program without the AI). Generate page: expected path per run, timing chart.
- `charts.py` (Altair Gantt: states + outputs), `sim_view.py` (result table, safety column, chart).

**Tests**: smoke test all passed; 3 default scenarios PASS on known-good code; two_pieces PASS; a removed interlock is caught as a safety violation (1 scan); full orchestrator run PASS.

**Open**: violation message names the state after the bad scan; expected path for sequence-changing requests is manual. Timing chart not yet looked at in a browser by a person.

**Next:** Phase 4 – Generate-page upgrade: request templates, follow-up chat on a result, approve/reject with code-hash gate (R11), optional reviewer model.

## Phase 3b – fixes from "things to know" (2026-12-13) ✅
- Safety violation now names the state whose scan caused it (`iStateRan` in SIM_MACHINE): removed-interlock test says state 40 (was 50).
- AI proposes `EXPECTED_PATH:` when it changes the sequence; used only if no typed path, risk = structure, valid, and all states exist; PASS is marked "confirm"; Confirm button on the Generate page.
- Scenarios that need a removed state are SKIPPED, not failed.
- Timing chart looked at (headless Edge screenshot); made full width.

## Phase 4 – Generate page upgrade (2026-12-13) ✅
- Request templates with fill-in fields (`templates.py`).
- Follow-up ("refine this result"): starts from the generated program; checks/risk still against the current PLC_PRG.
- Approve / reject (`approvals.py`, R11): only PASS runs; structure changes need "I reviewed"; AI path must be confirmed; stores the sha256 of the exact tested code; `verify()` refuses any other code.
- Optional reviewer model (AI settings → 6): verdict ok/concern + notes, advice only.

## Phase 5 – Code & machine page (2026-12-13) ✅
- State table (what, goes to, outputs on) and I/O table from PLC_PRG; code view; machine description editor with diff preview.
- "Adopt approved program" as the new current `PLC_PRG.st` (hash re-checked, backup first).

## Phase 6 – History & audit (2026-12-13) ✅
- `audit.py`: append-only `runs/audit.jsonl` with a hash chain (edit/delete detected). Events: run start/end, tests, decisions, adopt, settings saved (changed field names), key saved/removed (name only), dry run, deploy, rollback.
- History page: all runs (filter, search), run details (sim chart, diff, log), audit log with chain check and CSV export.

## Phase 7 – Deploy to Pi (2026-12-13) ✅ built, ⚠ never run against the Pi
- `deploy.py` + `codesys_deploy.py`: gates (approved + hash, checks, no SIM_MACHINE in code or project, not the SIM project, simulation mode off), Pi project backup + old PLC_PRG saved, full download, start, boot application, read-only verify of one workpiece (PASS / NO_PIECE / FAIL), rollback.
- Deploy page: dry run (build in the Pi project, no login, not saved), deploy and rollback each need exactly `yes` typed, cleared after use.
- Tests: smoke test with CODESYS faked – wrong words ("Yes", "y", "yes ", …), unapproved and changed code are refused, no CODESYS call before all gates pass.

**Open**: real deploy and rollback never executed (needs the user at the machine). `create_boot_application()` / `OnlineChangeOption.Never` are from the CODESYS scripting API and are only proven by a real deploy. Pi dry run to be run once.
- Phase 7 dry run on the real Pi project (2026-12-13): DRYRUN_OK, 0 errors, simulation mode off, project file unchanged.

## Improvements after phase 7 (2026-12-13) ✅
- Gemini requests are **streamed**: the timeout is the wait for the next piece, not the whole answer (long answers no longer time out). Default timeout 300 s.
- New setting **Gemini thinking level** (default = model's own).
- Default model `gemini-3.8-flash`, fallback `gemini-3.5-flash` (3.5 is retired/rerouted and often overloaded).
- A run stops at once if CODESYS is open (before the AI call, not after it).
- Approve / reject / confirm-path also on the **History** page, so runs started from the command line can be approved (shared `decision_view.py`).
- CLAUDE.md updated (goal, files, Gemini facts, status, rule 2 and 4) – left uncommitted for the user.

**Live test "Skip milling" (real Gemini, CODESYS): PASS in try 1** (595 s, Gemini slow: one 300 s timeout, then 174 s). The AI moved 50 → 70, removed states 60 and 65, proposed `EXPECTED_PATH: 20, 30, 35, 40, 50, 70, 90, 95, 96, 97, 100, 110, 20`; risk = structure; build 0 errors; normal piece PASS on the new path; drill-sensor-stuck PASS (900, iFaultState 70); stop-during-milling SKIPPED. Result marked "confirm the path". Note: the AI also removed the unused state 80 – not requested; the "I reviewed" tick is meant for exactly this.

**Next:** user approves/rejects the skip-milling run; first real deploy together with the user at the machine (typed `yes`).
