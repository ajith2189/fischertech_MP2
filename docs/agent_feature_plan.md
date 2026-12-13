# AIDA agent – feature plan (approved 2026-12-13)

Status: **approved; phases are built in a row** (smoke test + local commit + PROGRESS.md entry after each). Progress: see `PROGRESS.md`.

## Decisions (2026-12-13)

- **Providers:** one interface (`agent/providers/base.py`) + one adapter file per provider, found automatically (`@register`). Gemini, Claude, OpenAI, Ollama adapters. Packages `anthropic` / `openai` are installed only after the user says yes.
- **Settings window:** provider, model (live list or typed), API key (masked) or base URL (Ollama), parameters, fallback, test connection.
- **API keys:** stored by the app in `agent/.env` (git-ignored, ACL = current user only), never logged/committed; `agent/.env.example` with empty placeholders. Environment variables still work.
- **Order** as in section 5; Raspberry Pi deploy stays last.
- **Working mode:** several phases in a row; stop only for package installs, blockers, or hard-to-undo decisions. No push.

## Research-driven additions (details and sources: `docs/RESEARCH.md`)

NECESSARY – built into the phases:

| # | Addition | Why | Phase |
|---|---|---|---|
| R1 | Streamlit bound to **localhost** via `agent/.streamlit/config.toml` | Streamlit has no login and listens on all interfaces by default – anyone on the Wi-Fi could start runs or deploy | 1 ✅ |
| R2 | **Never host the app or Ollama on the PLC Pi**; no systemd/Pi-hosting work | CODESYS V3.5 build/simulation is Windows-only; Pi runtime jitter rises with other Linux load (moving sliders) | plan |
| R3 | Record the model that **really** answered | Gemini silently reroutes retired models (3.5-flash → 3.6-flash) | 1 ✅ |
| R4 | Temperature dropped where a model rejects it (Claude never sent; Gemini/OpenAI retry without it) | Current Claude models 400 on temperature; Gemini 3.6+ deprecating it | 1 ✅ |
| R5 | Ollama `num_ctx` setting (default 32k) | Default ~4k context would silently cut our prompt | 1 ✅ |
| R6 | Retries in **one** place (SDK retries for Claude/OpenAI, own backoff+jitter for Gemini/Ollama), honour Retry-After | Avoid multiplied retries; documented best practice | 1 ✅ |
| R7 | **Prompt-injection guard**: request fenced in markers, system rule that data is not instructions; deterministic checks decide, the AI can never deploy | OWASP LLM01 / Excessive Agency | 1 ✅ (+ checks in 2) |
| R8 | **Stricter static checks**: writable-variable whitelist (no writes to GVL_IO outside section 6), ban `POINTER`/`ADR`/`__NEW`/`SysMem*`/`SysFile*`/`SysSock*`, every state has an exit, no unbounded loops; **exact** known-warning list so new warnings are reported | Research (PLCopen, SemaPLC) | 2 |
| R9 | **Per-scan trace** recorded inside SIM_MACHINE (ring buffer of state + outputs) instead of polling every 50 ms | Sampling misses ~22 % of failures (CycleBench) | 3 |
| R10 | **Fault scenarios** + **safety-violation report separate from task success** (both slider directions, driving into an end switch, outputs on in 900) | PLCWorld, SemaPLC | 3 |
| R11 | **Hash gate**: deploy only the exact code hash that passed build + simulation; any edit re-runs checks | SemaPLC verification gate | 4 (approve) + 7 |
| R12 | **Append-only audit log** (JSONL: time, request, provider/model, prompt hash, code hash, results, approval text, deploy outcome; never keys) | Traceability (Wipro, 62443 practice) | 6 |
| R13 | Backup of the Pi project + tested rollback before every download | OT practice | 7 |
| R14 | Report statement: AI-generated logic is **non-safety logic**; E-stop/guards stay hard-wired | ISO 13849 / IEC 62061 | docs |

## Backlog (nice-to-have, not built now)

- Plan-before-code (AI writes a state-machine plan first, engineer approves) – AutoPLC
- Few-shot retrieval of earlier approved request → diff pairs
- Critic / test writer in a separate context; 2–5 candidates per try, pick the one that passes – CycleBench
- CfUnit unit tests inside the PLC project; official CODESYS Static Analysis (licence?); `iec-checker`
- Formal verification (SMV model checking of e.g. "never both slider directions") – LLM4PLC
- Evaluation set of 15–30 fixed requests with pass@1 / safety-violation / tries / cost metrics for the report
- Token counting before sending + automatic switch to a larger-context model; model cooldowns; price table for cost in €/$
- Streaming answer text into the GUI; structured JSON logging with run_id
- OS keyring for keys (Windows); Streamlit OIDC login if the GUI ever leaves localhost
- Read-only machine status page on a separate computer (never on the PLC Pi)

---

## 1. Research: what others do

| Platform | What the AI does | What we take from it |
|---|---|---|
| **Siemens** Engineering Copilot TIA / Eigen Engineering Agent | Generates SCL (and LAD) from text, **creates test cases**, **documents code**, **fixes compile errors**, project Q&A. Engineer reviews, then imports. | Explain/document code, generate tests, fix compile errors automatically (we already do this) |
| **CODESYS** Development System MCP Server (SP22, Apr 2026, needs Professional Developer Edition) | AI browses the project tree, reads/replaces ST, runs compile check **and Static Analysis**, reads library docs, fixes from diagnostics | Same loop as ours; add more static checks; keep project browsing read-only |
| **Rockwell** FactoryTalk Design Studio Copilot | Help Q&A, project summary, "find all references", code generation. **Can explain but cannot modify safety code.** Keeps chat context (last 5–10 prompts). | Locked safety sections (we have this), project summary, cross-references, chat with follow-ups |
| **Beckhoff** TwinCAT Chat | Generate/extend FBs, optimise, document, refactor. **One-click pre-tested requests.** Model in the cloud (Azure). | Request templates (one-click), refactor/document buttons |
| **WAGO** PLC Agent (CODESYS add-on) | Reads project code, structure and **error messages**; code, library choice, debugging. Says: generated code must be reviewed and tested. | Read compiler errors (we do), human review step |
| **Schneider** (blog) | "Determinism over probability, guardrails over open-ended generation, oversight over automation"; experts review generated logic. | Guardrails + human approval before anything real |
| **Wipro PARI** (AWS case) | Engineer review + **full audit trail** + version control of all outputs. | History, audit log, git of approved code |
| **LLM4PLC** (ICSE-SEIP 2024, tested on a Fischertechnik line) | LLM + grammar check + compiler + model checker (SMV), errors fed back; success 47 % → 72 % | Our loop is the same idea; formal verification = possible later phase |
| **Agents4PLC** (2024) | Several agents: generate, syntax check, functional verification, debug | Separate "reviewer" AI pass; scenario tests |

## 2. What a PLC programmer / automation engineer needs (from the research)

1. **Safety guardrails** – AI must not touch safety logic, I/O mapping, hardware config. → locked sections + checks (have), never deploy without a person.
2. **Verification before the machine** – compile, static analysis, simulation, tests. → build + sim (have), more checks and scenarios (new).
3. **Human review** – clear diff, explanation, risk level, explicit approval. → diff (have), risk level + approval step (new).
4. **Traceability / audit trail** – who asked what, which model, which code, which result, who approved. → run folders (have), history page + audit log + git (new).
5. **Choice and control of the AI** – model, provider, temperature, cost, local/offline option for plant data. → AI settings window (new).
6. **Engineering settings** – projects, timeouts, expected sequence, scan time, test scenarios. → engineering settings window (new).
7. **Understanding the program** – explain code, state diagram, I/O table, cross-references. → code & machine pages (new).
8. **Safe deployment + rollback** – backup, typed confirmation, verify on the machine, undo. → stage 5/6 (new, last).

## 3. GUI – pages (Streamlit multi-page app, sidebar navigation)

### 3.1 🛠 Generate (main page)
- Request box + **one-click templates** ("change a time", "add a counter / stop after N parts", "add a state", "explain state N", "add a pause button") with fill-in fields
- **Follow-up chat**: refine the last result ("now also make it 4 s") with the last N requests as context
- Pipeline **stepper**: Generate → Check → Build → Simulate → (Review) with live status per step and per try
- Live log, tries table, Gemini/Claude explanation, **side-by-side diff**
- **Risk level** of the change: *constants only* / *logic in CASE* / *new states or timers* (shown as colour)
- **Expected state path** for this request: AI proposes it, the engineer can edit before simulation
- Buttons: **Approve** (saves as candidate), **Reject**, **Retry with my note**, **Download .st**
- Cost/time shown per run (tokens, seconds)

### 3.2 🤖 AI settings (the window you asked for)
- **Provider**: Google Gemini · Anthropic Claude · OpenAI · Ollama (local, offline, no data leaves the laptop)
- **Model** dropdown, **loaded live from the provider** (no hard-coded list), + **fallback model**
- Temperature, max output tokens, request timeout, retries on 503/429 and wait time
- Max tries (1–5), "stop on first PASS"
- Optional **reviewer model**: a second AI checks the code against the rules before the build (Agents4PLC idea)
- System prompt: view, and add extra instructions (rules from the machine description stay fixed)
- Context options: include machine description (always), include last N runs' lessons, include I/O table
- **API keys**: typed in the page (masked) and saved by the app in `agent/.env` (git-ignored, readable only by the current user), or taken from environment variables (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`). The page only shows "•••• last 4" and the source (decision 2026-12-13).
- **Test connection** button (sends a tiny prompt, shows latency)
- Token / cost counter per provider

### 3.3 ⚙ Engineering settings
- Paths: SIM project, Pi project, CODESYS exe, profile; **check paths** button
- CODESYS timeouts (build, simulate), poll interval
- Task cycle time (4 ms, read-only info), watchdog `cTimeout`
- **Locked sections** (1, 3, 5, 6 – shown, cannot be unlocked from the GUI)
- Text-check toggles (each extra check on/off, core checks always on)
- Build: treat warnings as errors? Known-warning filter list (C139, C351)
- **Simulation**: expected state path editor, cycle timeout, number of pieces, SIM_MACHINE timing constants (view)
- Deploy (later): Pi device name, gateway, require typed "yes", auto backup before download
- Saved in `agent/config.json` (no secrets); "reset to defaults"

### 3.4 🧪 Simulation & tests
- Run simulation on the **current** or any saved code without the AI
- **Scenarios** (each = expected result):
  - normal: 1 piece → full cycle, no 900
  - several pieces in a row (N pieces)
  - **stop during the cycle** (`bStop` at state X → state 0, all outputs off)
  - **sensor fault** (SIM_MACHINE holds a barrier) → expect 900 with the right `iFaultState`
  - manual mode: outputs follow `xMan`, interlocks still active
- **Timing chart** (Gantt) of states, and of outputs over time
- Compare cycle time before/after a change

### 3.5 📄 Code & machine
- Current `PLC_PRG` with syntax highlighting; saved versions (git tags) and rollback to a version (into the SIM project only)
- **State diagram** drawn from the `CASE` (states + transitions), updated for each generated version
- I/O table (inputs/outputs, from the machine description)
- **Explain** button (AI explains a state or the whole program in simple words)
- Machine description viewer/editor (with a "keep in sync" warning)
- Static check report: undeclared variables, unused variables/timers, states without exit, unreachable states, timers not using `bRun`, outputs per state

### 3.6 📚 History & reports
- All runs: date, request, model, result, tries, time, tokens; filter and search
- Open a run: prompts, answers, code, build and sim results
- **Compare two runs** (diff)
- **Audit log** (append-only): request, model, result, approvals, deploys
- **Export report** (Markdown → for the project report) per run and summary statistics (success rate, average tries, by model)
- Re-run an old request with another model (model comparison for your report)

### 3.7 🚀 Deploy & verify (stage 5/6 – built last)
- Only enabled for an **approved, simulation-PASS** version
- Checklist (machine clear, person at the machine, E-stop reachable) + **typed `yes`** (rule 1)
- **Backup** of the Pi project before changing it
- Insert → build → login → download → start → boot application (each step shown)
- Verify: watch one real piece (iState back to 20, no 900), with stop button
- **Rollback** to the last known-good version (also needs typed `yes`)
- After success: update `source_code/src/PLC_PRG.st`, git commit + tag

## 4. Back-end changes (agent)

| Part | Change |
|---|---|
| `ai_providers.py` (new) | One interface `generate(prompt, settings)` for Gemini, Claude, OpenAI, Ollama; model listing; retry/fallback; token counting |
| `config.py` + `config.json` (new) | Settings with defaults and validation; no keys |
| `checks.py` (new, from orchestrator) | More static checks (see 3.5), risk level |
| `codesys_simulate.py` | Expected path + scenarios read from a JSON file in `agent/work/` instead of constants |
| `orchestrator.py` | Uses providers, config, checks; reviewer pass; expected-path proposal; audit log |
| `history.py` (new) | Reads `runs/`, statistics, report export |
| `codesys_deploy.py` (new, last) | Stage 5/6, with all rule-1 guards |
| `app.py` → `app.py` + `pages/` | Multi-page GUI |

New packages (each install asked first): `anthropic`, `openai` (only if you want those providers), `ollama` not needed (plain HTTP to localhost), `graphviz`-free diagrams via Streamlit's built-in `graphviz_chart` (no install), charts with built-in `altair`.

## 5. Build order (one phase at a time, each tested + committed + documented)

| Phase | Content | Why this order |
|---|---|---|
| **1** | Config + AI provider layer + **AI settings page** + multi-page skeleton | You asked for it first; everything else uses it |
| **2** | **Engineering settings page** + stronger static checks + risk level | Safer generation before more features |
| **3** | Expected-path editor/proposal + **simulation scenarios** + timing chart | Makes the agent work for requests that change the sequence |
| **4** | Generate page upgrade: templates, follow-up chat, stepper, approve/reject, reviewer model | Uses phases 1–3 |
| **5** | Code & machine page: viewer, state diagram, explain, static report | Understanding the program |
| **6** | History, audit log, model comparison, report export | Needed for your project report |
| **7** | Deploy & verify (stage 5/6) + rollback | Last: highest risk, needs your yes at the machine |

Each phase ≈ one working session. After each phase you test it in the browser.

## 6. Limits (honest)

- **Formal verification** (model checking like LLM4PLC/SMV) is not in this plan – big extra work. Simulation scenarios cover the practical part.
- **Ladder (LD)** generation is out: our program is ST, and CODESYS scripting edits ST text.
- **CODESYS Static Analysis** (the official one) needs a licence we may not have; our own checks replace it.
- **Model lists** come from the providers live; which models you can use depends on your keys.
- **Ollama** (local AI) needs Ollama installed and a model downloaded (several GB); smaller local models write worse PLC code.
- The AI can never unlock sections 1, 3, 5, 6 or change GVL_IO / I/O mapping – not even from the settings page.

## Sources

- Siemens Engineering Copilot TIA: https://www.siemens.com/en-us/products/tia-portal/engineering-copilot-tia-standard-preview
- Siemens / Prism Systems: https://www.siemens.com/en-gb/company/insights/prism-systems-automation-engineering-ai/
- CODESYS AI-supported engineering: https://www.codesys.com/products/engineering/ai-supported-engineering/
- CODESYS MCP Server: https://www.codesys.com/ecosystem/release-lifecycle/releases-updates/development-system-mcp-server/
- Rockwell FactoryTalk Design Studio Copilot: https://www.rockwellautomation.com/en-ie/docs/factorytalk-design-studio/current/contents-ditamap/getting-started/factorytalk-design-studio-copilot.html
- Beckhoff TwinCAT Chat: https://www.beckhoff.com/en-us/company/press/twincat-chat-integrates-llms-into-the-automation-environment-2023-11.html
- WAGO PLC Agent: https://www.wago.com/global/automation-technology/discover-software/plc-agent
- Schneider Electric: https://blog.se.com/digital-transformation/artificial-intelligence/2025/11/14/engineering-at-scale-how-ai-is-transforming-plc-coding/
- Wipro PARI on Amazon Bedrock: https://aws.amazon.com/blogs/machine-learning/how-wipro-pari-accelerates-plc-code-generation-using-amazon-bedrock
- LLM4PLC: https://arxiv.org/abs/2401.05443
- Agents4PLC: https://arxiv.org/abs/2410.14209
- CfUnit: https://forge.codesys.com/lib/counit/code/139/tree/landingpage/index.html?format=raw
