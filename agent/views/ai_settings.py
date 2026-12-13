"""AI settings page: provider, model, API key / base URL, parameters, fallback, test connection."""

import streamlit as st
from pydantic import ValidationError

import llm
from config import AISettings, Settings, load_settings, save_settings
from providers import REGISTRY, LLMError
from secrets_store import delete_secret, set_secret

st.title("🤖 AI settings")
settings, cfg_error = load_settings()
if cfg_error:
    st.warning(cfg_error)
ai = settings.ai
names = list(REGISTRY)


def label(name: str) -> str:
    s = llm.provider_status(name, ai)
    icon = "✅" if s["installed"] and (not s["needs_key"] or s["key_source"] != "not set") else "⚠️"
    return f"{icon} {s['label']}"


def model_picker(key: str, provider: str, current: str) -> str:
    """Model: choose from the live list (if loaded) or type a name."""
    models = st.session_state.get(f"models_{provider}", [])
    examples = REGISTRY[provider].model_examples
    options = sorted(set(models) | set(examples) | ({current} if current else set()))
    col1, col2 = st.columns([3, 1])
    with col2:
        st.write("")
        if st.button("Load models", key=f"load_{key}", help="Ask the provider which models your key can use"):
            try:
                st.session_state[f"models_{provider}"] = llm.make_provider(provider, ai).list_models()
                st.rerun()
            except LLMError as e:
                st.error(f"{e.kind}: {e.message[:200]}  \n{e.hint}")
    with col1:
        typed = st.checkbox("Type a model name", key=f"type_{key}", value=not options)
        if typed:
            return st.text_input("Model name", value=current, key=f"text_{key}").strip()
        index = options.index(current) if current in options else 0
        return st.selectbox("Model", options, index=index, key=f"sel_{key}",
                            help=f"{len(models)} models loaded from the provider" if models
                            else "Examples only - press 'Load models' for the real list")


# ------------------------------------------------------------------ provider + key
st.subheader("1. Provider")
provider = st.selectbox("Provider", names, index=names.index(ai.provider) if ai.provider in names else 0,
                        format_func=label)
status = llm.provider_status(provider, ai)

if not status["installed"]:
    st.warning(f"The Python package **{status['package']}** is not installed. "
               f"Ask for it to be installed: `pip install {status['package']}` (inside agent/.venv).")

base_urls = dict(ai.base_urls)
if status["needs_key"]:
    st.markdown(f"**API key** (`{status['key_env']}`): {status['key_masked']} "
                f"· source: *{status['key_source']}*")
    with st.form(f"key_{provider}", clear_on_submit=True):
        new_key = st.text_input("Set a new key", type="password",
                                help="Saved only in agent/.env (git-ignored, readable only by your user). "
                                     "Never shown again, never logged.")
        c1, c2 = st.columns(2)
        save_key = c1.form_submit_button("Save key")
        remove_key = c2.form_submit_button("Remove key from agent/.env",
                                           disabled=status["key_source"] != "file")
    if save_key and new_key.strip():
        set_secret(status["key_env"], new_key)
        st.success("Key saved.")
        st.rerun()
    if remove_key:
        delete_secret(status["key_env"])
        st.success("Key removed from agent/.env (an environment variable, if set, is still used).")
        st.rerun()
else:
    base_urls[provider] = st.text_input("Base URL", value=status["base_url"] or "",
                                        help="Where the local server listens, e.g. http://localhost:11434")
if provider == "openai":
    base_urls["openai"] = st.text_input("Base URL (optional)", value=ai.base_urls.get("openai", ""),
                                        help="Leave empty for api.openai.com, or any OpenAI-compatible server")

# ------------------------------------------------------------------ model
st.subheader("2. Model")
model = model_picker("main", provider, ai.model if provider == ai.provider else "")

# ------------------------------------------------------------------ parameters
st.subheader("3. Parameters")
c1, c2 = st.columns(2)
with c1:
    send_temp = st.checkbox("Send temperature", value=ai.temperature is not None,
                            disabled=not status["supports_temperature"],
                            help="Off = provider default. Current Claude models do not accept it.")
    temperature = st.slider("Temperature (low = more predictable code)", 0.0, 2.0,
                            ai.temperature if ai.temperature is not None else 0.2, 0.05,
                            disabled=not send_temp or not status["supports_temperature"])
    max_out = st.number_input("Max output tokens (0 = provider default)", 0, 200000, ai.max_output_tokens, 1000)
    timeout = st.number_input("Request timeout (s)", 5, 1800, int(ai.timeout_s), 5)
with c2:
    retries = st.number_input("Retries on 429 / 5xx / timeout", 0, 10, ai.retries)
    retry_wait = st.number_input("First retry wait (s, doubles each time)", 0, 120, int(ai.retry_wait_s))
    max_tries = st.number_input("Max tries per request (generate→check→build→simulate)", 1, 5, ai.max_tries)
    levels = ["default", "minimal", "low", "medium", "high", "xhigh"]
    gthink = st.selectbox("Gemini thinking level", levels, index=levels.index(ai.gemini_thinking),
                          help="Only used by Gemini 3+. Lower = faster answers, less reasoning. "
                               "'default' = the model's own setting.")
    effort = st.selectbox("Claude effort", ["low", "medium", "high", "xhigh", "max"],
                          index=["low", "medium", "high", "xhigh", "max"].index(ai.claude_effort),
                          help="Only used by Claude: how deeply it thinks")
    num_ctx = st.number_input("Ollama context (num_ctx)", 2048, 262144, ai.ollama_num_ctx, 4096,
                              help="Ollama's default (~4k) is too small for our prompt")

# ------------------------------------------------------------------ fallback
st.subheader("4. Fallback (used when the main model fails)")
fb_enabled = st.checkbox("Use a fallback model", value=ai.fallback_enabled)
fb_provider, fb_model = ai.fallback_provider, ai.fallback_model
if fb_enabled:
    fb_provider = st.selectbox("Fallback provider", names,
                               index=names.index(ai.fallback_provider) if ai.fallback_provider in names else 0,
                               format_func=label, key="fb_provider")
    fb_model = model_picker("fb", fb_provider, ai.fallback_model if fb_provider == ai.fallback_provider else "")

# ------------------------------------------------------------------ instructions
st.subheader("5. Extra instructions")
st.caption("Added to the fixed system rules. The locked sections (1, 3, 5, 6) and the safety checks "
           "cannot be changed from here.")
extra = st.text_area("Extra instructions for the AI", value=ai.extra_instructions, max_chars=4000)

# ------------------------------------------------------------------ reviewer
st.subheader("6. Reviewer (second opinion, advice only)")
st.caption("After a PASS, a second model reads the request and the diff and says 'ok' or 'concern'. "
           "It never blocks a run and never approves anything; a person decides.")
rv_enabled = st.checkbox("Ask a reviewer model after a PASS", value=ai.reviewer_enabled)
rv_provider, rv_model = ai.reviewer_provider, ai.reviewer_model
if rv_enabled:
    rv_provider = st.selectbox("Reviewer provider", names,
                               index=names.index(ai.reviewer_provider) if ai.reviewer_provider in names else 0,
                               format_func=label, key="rv_provider")
    rv_model = model_picker("rv", rv_provider, ai.reviewer_model if rv_provider == ai.reviewer_provider else "")

# ------------------------------------------------------------------ save / test
st.divider()
try:
    new_ai = AISettings(provider=provider, model=model, fallback_enabled=fb_enabled,
                        fallback_provider=fb_provider, fallback_model=fb_model,
                        temperature=temperature if send_temp else None, max_output_tokens=max_out,
                        timeout_s=timeout, retries=retries, retry_wait_s=retry_wait, max_tries=max_tries,
                        claude_effort=effort, gemini_thinking=gthink, ollama_num_ctx=num_ctx, extra_instructions=extra,
                        base_urls={k: v for k, v in base_urls.items() if v},
                        reviewer_enabled=rv_enabled, reviewer_provider=rv_provider,
                        reviewer_model=rv_model or ai.reviewer_model)
    valid = bool(model)
    if not model:
        st.error("Choose or type a model name.")
except ValidationError as e:
    new_ai, valid = None, False
    st.error(f"Invalid settings: {e}")

c1, c2, c3, c4 = st.columns(4)
if c1.button("💾 Save settings", type="primary", disabled=not valid):
    save_settings(settings.model_copy(update={"ai": new_ai}))
    st.success("Saved to agent/config.json. New runs use these settings.")
if c2.button("Test main model", disabled=not valid):
    with st.spinner(f"Asking {provider}/{model} …"):
        try:
            r = llm.make_provider(provider, new_ai).test_connection(model, timeout_s=min(new_ai.timeout_s, 120))
            st.success(f"✅ {r.provider}/{r.model} answered in {r.seconds:.1f} s: {r.text.strip()[:80]!r}")
        except LLMError as e:
            st.error(f"❌ {e.kind}: {e.message[:300]}  \n{e.hint}")
if c3.button("Test fallback", disabled=not (valid and fb_enabled)):
    with st.spinner(f"Asking {fb_provider}/{fb_model} …"):
        try:
            r = llm.make_provider(fb_provider, new_ai).test_connection(fb_model, timeout_s=min(new_ai.timeout_s, 120))
            st.success(f"✅ {r.provider}/{r.model} answered in {r.seconds:.1f} s: {r.text.strip()[:80]!r}")
        except LLMError as e:
            st.error(f"❌ {e.kind}: {e.message[:300]}  \n{e.hint}")
if c4.button("Reset AI settings to defaults"):
    save_settings(settings.model_copy(update={"ai": AISettings()}))
    st.rerun()

with st.expander("Providers overview"):
    st.dataframe([{
        "provider": REGISTRY[n].label,
        "package": REGISTRY[n].package or "– (none needed)",
        "installed": "yes" if llm.provider_status(n, ai)["installed"] else "NO",
        "key": llm.provider_status(n, ai)["key_source"],
        "SDK retries itself": "yes" if REGISTRY[n].sdk_retries else "no (agent retries)",
    } for n in names], hide_index=True, width="stretch")
    st.caption("Add a provider: one new file in agent/providers/ with @register - no other change.")
