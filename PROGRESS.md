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
