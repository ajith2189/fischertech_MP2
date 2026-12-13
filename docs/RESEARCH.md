# Research for the AIDA agent (2026-12-13)

Three parallel research passes (official docs, vendor pages, arXiv). Items marked **[unverified]** could not be confirmed from a fetched source.
What was done with each finding is in `docs/agent_feature_plan.md` → "Research-driven additions" and "Backlog".

---

## 1. LLM providers (SDKs, models, errors, limits)

### Google Gemini – `google-genai` 3.9.0
- Client `genai.Client(api_key=…, http_options=types.HttpOptions(timeout=<ms>, retry_options=…))`; `models.generate_content`, `generate_content_stream`, `models.list`, `count_tokens`. [S2]
- **`gemini-3.5-flash` (our old default) is retired in AI Studio and silently routed to `gemini-3.6-flash`**; `gemini-2.5-pro` → `gemini-3.8-flash`. Record the model that actually answered (`response.model_version`). [S3]
- **Gemini 3.6+ / 4 ignore `temperature`/`top_p`/`top_k`** (deprecation headers now, 400 "in a future release"). [S4]
- Current models: `gemini-4-hydrogen` (1M context, 65k output, "everyday coding"), `gemini-4-neon`, `gemini-4-carbon`; previous generation `gemini-3.8-flash`, `gemini-3.6-flash`. [S1, S7]
- Errors: `google.genai.errors.APIError` (`.code`, `.message`). Retry 408/429/5xx; never 400/402/403. Built-in retry default is unclear (docs vs source) → set it yourself or retry in your own code. [S4, S6]
- Rate limits per project (RPM/TPM/RPD, tiers Free → Tier 3); per-model free-tier numbers only in AI Studio **[unverified]**. [S8]

### Anthropic Claude – `anthropic` 2.20.0
- `client.messages.create` / `client.messages.stream(...)` + `get_final_message()`; `client.models.list()`. [S10, S11]
- Current models: `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-fable-5-2` (1M context, 128k output). [S14]
- **Current models reject `temperature`** (400); depth via `output_config.effort` (Opus 5.5 default `medium`); thinking adaptive and cannot be disabled on Opus 5.5. [S9, claude-api reference]
- Errors: `AuthenticationError` 401, `PermissionDeniedError` 403, `NotFoundError` 404, `RateLimitError` 429 (`EnforcedSpendLimitReachedError` = don't retry), `OverloadedError` 529, `InternalServerError` 5xx, `APITimeoutError` (subclass of `APIConnectionError`). SDK retries 2× by default (honours `retry-after`); streams are not retried. [S12, S13]

### OpenAI – `openai` 3.68.0
- Responses API: `client.responses.create(model, instructions, input, max_output_tokens)` → `output_text`; `client.models.list()`. [S16]
- Current models (e.g. `gpt-6.3-astra`, `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`). Whether they accept `temperature` **[unverified]** → adapter retries without it on a 400. [S18, S19]
- Same error class family as Anthropic; SDK retries 2× by default. Hard spend-limit 429 should not be retried. [S16, S20]

### Ollama – REST, `http://localhost:11434`
- `POST /api/chat` `{model, messages, stream, options:{temperature, num_predict, num_ctx}}`; `GET /api/tags`. Streaming = NDJSON lines; errors can arrive **inside** a 200 stream as `{"error": …}`. 429 with `Retry-After`, 503 = queue full. [S21–S25]
- **Default context is only ~4k tokens** (<24 GiB VRAM) → our prompt would be cut; always set `num_ctx`. [S17]

### Multi-provider layer – best practice
- One interface + one error taxonomy; **retries in one place only** (SDK *or* own code, never both → (1+N)² calls); exponential backoff with jitter, honour `Retry-After`; retry only 408/429/5xx/timeouts; don't retry a stream that already produced text. [S26, S29]
- Fallback chain after retries; context-length errors go straight to a bigger model; cooldown for failing models; log which model really answered. [S26–S28]
- Count tokens before sending; track usage/cost per response with a price table in config. [S5, S13]

## 2. API keys, hosting, Raspberry Pi

- `.env` (git-ignored) or environment variables; Windows: restrict with `icacls <file> /inheritance:r /grant:r "%USERNAME%:F"`; Linux: `chmod 600`. OS keyring is strongest on Windows but usually unavailable on a headless Pi **[assessment]**. Never log keys, mask in UI, catch SDK errors before showing them. [S30–S32]
- **Streamlit listens on all interfaces unless `server.address` is set, and has no password protection** (only OIDC `st.login`). Bind to localhost; anyone on the Wi-Fi could otherwise start runs or deploy. [S33–S35]
- Streamlit on a Pi 4 (ARM64) is possible (pyarrow/pandas have aarch64 wheels; systemd unit with `Restart=on-failure`, journald) [S36, S37] – **but**:
  - **CODESYS V3.5 Development System + Scripting (needed for build and simulation) is Windows-only**; only CODESYS 4 lists Linux ARM64. A Pi-hosted app could not build or simulate. [S38, S39]
  - **CODESYS Control for Raspberry Pi has no hard real-time; jitter "depends especially on parallel executed Linux applications"** (≈50 µs typical, ≈400 µs max). The CODESYS Linux guide says avoid GUIs and load next to the runtime. [S40, S41]
  - **Recommendation: never run the agent app or Ollama on the PLC Pi.** Keep it a dedicated PLC; run the app on the laptop.
- **Ollama on a Pi**: 1–3B models at ~3–15 tokens/s → 5–15 min per PLC_PRG answer; small models are weak at IEC 61131-3. Not useful here; use cloud models or Ollama on a PC. [S42–S45]

## 3. PLC/LLM research and engineering practice

| arXiv | Paper | Take-away for us |
|---|---|---|
| 2401.05443 | LLM4PLC (ICSE-SEIP 2024, Fischertechnik testbed) | Our loop (grammar → compiler → verifier → feedback) is the same idea; success 47 % → 72 % |
| 2410.14209 | Agents4PLC | Separate agents (plan, code, debug, verify); stricter metrics syntax → compile → verified |
| 2412.02410 | AutoPLC (CODESYS-aware) | Plan the state machine in text first, retrieve similar examples, validate in the IDE; > 90 % compile |
| 2511.09122 | Vendor-aware RAG agents | Model competition, on-premise option for companies that won't send code to the cloud |
| 2610.28160 | Plant-aware agent | Graduated tool access; engineer approves every step with real-world effect |
| 2608.18565 | SemaPLC | **Verification gate: any edit invalidates earlier verdicts**; bounded repair |
| 2610.28675 | CycleBench | Execution pass ≈ 12 points below compile pass; **sampling every 5th scan misses ~22 % of failures → check every scan** |
| 2610.02982 | PLCWorld | **Report safety violations separately from task success**; failures remain after acceptance |

Engineering practice:
- Prompt injection: fence user text/documents, treat model output as untrusted, rely on deterministic checks; the LLM must never trigger a deploy (OWASP LLM01, "Excessive Agency"). [S46, S47]
- Static rules: PLCopen coding guidelines; open-source `iec-checker`; ban pointers/`ADR`/`__NEW`/system libraries in generated code; bounded loops only. [S48, S49]
- Safety: a standard PLC is not safety-rated – E-stop/guarding must stay in hard-wired or safety-rated hardware (ISO 13849 / IEC 62061). AI-generated logic is non-safety logic only. **[standards not read, vendor summaries]** [S50, S51]
- IEC 62443 / CODESYS security: runtime user management, encrypted communication, gateway on localhost. [S52, S53]
- Backup the PLC project before every download; tested rollback; append-only audit trail with code hashes and approvals; pytest for non-CODESYS parts; structured logging. **[general practice]**

## Sources
- S1 https://ai.google.dev/gemini-api/docs/models · S2 https://pypi.org/project/google-genai/ · S3 https://ai.google.dev/gemini-api/docs/deprecations · S4 https://ai.google.dev/gemini-api/docs/troubleshooting · S5 https://docs.cloud.google.com/gemini/platform/models/retry-strategy · S6 https://github.com/googleapis/python-genai/blob/main/google/genai/_api_client.py · S7 https://ai.google.dev/gemini-api/docs/models/gemini-4-hydrogen · S8 https://ai.google.dev/gemini-api/docs/rate-limits
- S9 https://platform.claude.com/docs/en/models/opus-5-5/migration-guide · S10 https://pypi.org/project/anthropic/ · S11 https://platform.claude.com/docs/en/cli-sdks-libraries/sdks/python · S12 https://platform.claude.com/docs/en/api/handle-errors · S13 https://platform.claude.com/docs/en/api/errors · S14 https://platform.claude.com/docs/en/models/overview · S15 https://platform.claude.com/docs/en/api/rate-limits
- S16 https://pypi.org/project/openai/ · S18 https://developers.openai.com/api/docs/models · S19 https://developers.openai.com/api/docs/models/gpt-6.2-sol · S20 https://developers.openai.com/api/docs/guides/rate-limits
- S17 https://docs.ollama.com/context-length · S21 https://docs.ollama.com/api/chat · S22 https://docs.ollama.com/api/tags · S23 https://docs.ollama.com/modelfile · S24 https://docs.ollama.com/api/streaming · S25 https://docs.ollama.com/api/errors
- S26 https://docs.litellm.ai/docs/routing · S27 https://docs.litellm.ai/docs/proxy/reliability · S28 https://docs.litellm.ai/docs/router/learn/reliability · S29 https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/ (not fetched)
- S30 https://docs.streamlit.io/develop/concepts/connections/secrets-management · S31 https://pypi.org/project/keyring/ · S32 https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/icacls · S33 https://docs.streamlit.io/develop/api-reference/configuration/config.toml · S34 https://github.com/streamlit/streamlit/blob/develop/lib/streamlit/config.py · S35 https://docs.streamlit.io/develop/concepts/connections/authentication
- S36 https://pypi.org/project/pyarrow/ · S37 https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html · S38 https://us.codesys.com/products/engineering/codesys-4/ · S39 https://content.helpme-codesys.com/en/CODESYS%204/_c4_start_page.html · S40 https://store.codesys.com/media/n98_media_assets/files/2302000032-F/4/CODESYS%20Control%20for%20Raspberry%20Pi%20MC%20SL_en.pdf · S41 https://content.helpme-codesys.com/en/CODESYS%20Control/_rtsl_performance_optimization_linux.html
- S42 https://arxiv.org/html/2511.07425v1 · S43 https://www.stratosphereips.org/blog/2025/6/5/how-well-do-llms-perform-on-a-raspberry-pi-5 · S44 https://simeononsecurity.com/articles/ai-models-raspberry-pi-4-5/ · S45 https://ollama.com/library/qwen2.5-coder
- arXiv: https://arxiv.org/abs/2401.05443 · https://arxiv.org/abs/2410.14209 · https://arxiv.org/abs/2412.02410 · https://arxiv.org/abs/2511.09122 · https://arxiv.org/abs/2610.28160 · https://arxiv.org/abs/2608.18565 · https://arxiv.org/abs/2610.28675 · https://arxiv.org/abs/2610.02982
- S46 https://genai.owasp.org/llmrisk/llm01-prompt-injection/ · S47 https://genai.owasp.org/llm-top-10/ · S48 https://www.plcopen.org/guidelines/software-construction-guidelines/ · S49 https://github.com/jubnzv/iec-checker · S50 https://powersafeautomation.com/resources/knowledge-hub/guides/guide-safety-plc-vs-standard-plc-and-why-a-plc-is-not-a-safety-device · S51 https://www.eaton.com/gb/en-gb/markets/machine-building/service-and-support-machine-building-moem-service-eaton/blogs/Standards-EN-ISO-13849-and-IEC-62061-Blog-Eaton.html · S52 https://us.codesys.com/ecosystem/security/ · S53 https://customers.codesys.com/fileadmin/data/customers/security/CODESYS-Security-Whitepaper.pdf
