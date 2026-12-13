"""
llm.py - call the configured AI with retries and fallback.

Order: primary (provider, model) -> fallback (provider, model) if enabled.
Retryable errors (429, 5xx, timeout, network) are retried with exponential
backoff + jitter, honouring Retry-After. Providers whose SDK already retries
(sdk_retries=True) are not retried again here. Other errors (bad key, unknown
model, refused, not installed) go straight to the fallback.
"""

import random
import time

from config import AISettings
from providers import REGISTRY, LLMError, LLMRequest, LLMResponse, Provider, get_provider_class
from secrets_store import get_secret

MAX_WAIT_S = 60


def make_provider(name: str, ai: AISettings) -> Provider:
    cls = get_provider_class(name)
    key = get_secret(cls.key_env) if cls.key_env else None
    return cls(api_key=key, base_url=ai.base_urls.get(name) or cls.default_base_url)


def build_request(ai: AISettings, provider: Provider, model: str, system: str, prompt: str) -> LLMRequest:
    return LLMRequest(
        system=system, prompt=prompt, model=model,
        temperature=ai.temperature if provider.supports_temperature else None,
        max_output_tokens=ai.max_output_tokens, timeout_s=ai.timeout_s, retries=ai.retries,
        options={"claude_effort": ai.claude_effort, "ollama_num_ctx": ai.ollama_num_ctx,
                 "gemini_thinking": ai.gemini_thinking},
    )


def chain(ai: AISettings) -> list[tuple[str, str]]:
    items = [(ai.provider, ai.model)]
    if ai.fallback_enabled and ai.fallback_model and (ai.fallback_provider, ai.fallback_model) != items[0]:
        items.append((ai.fallback_provider, ai.fallback_model))
    return items


def generate(ai: AISettings, system: str, prompt: str, log=print, sleep=time.sleep) -> LLMResponse:
    """Return the first successful answer, or raise LLMError describing every failure."""
    failures = []
    for name, model in chain(ai):
        try:
            provider = make_provider(name, ai)
        except LLMError as e:
            failures.append(e)
            continue
        attempts = 1 if provider.sdk_retries else ai.retries + 1
        for attempt in range(1, attempts + 1):
            try:
                return provider.complete(build_request(ai, provider, model, system, prompt))
            except LLMError as e:
                failures.append(e)
                if not e.retryable or attempt == attempts:
                    log(f"  {name}/{model}: {e.kind} - {e.message[:150]}")
                    break
                wait = e.retry_after or min(ai.retry_wait_s * 2 ** (attempt - 1), MAX_WAIT_S)
                wait *= random.uniform(0.8, 1.2)                     # jitter
                log(f"  {name}/{model} attempt {attempt}: {e.kind} - retry in {wait:.0f} s")
                sleep(wait)
    summary = "; ".join(f"{e.provider} {e.kind}" for e in failures) or "no provider configured"
    last = failures[-1] if failures else None
    raise LLMError(last.kind if last else "unknown", "all", f"all models failed: {summary}")


def provider_status(name: str, ai: AISettings) -> dict:
    """For the GUI: is the package installed, is a key set (never the key itself)."""
    from secrets_store import masked, secret_source
    cls = REGISTRY[name]
    return {
        "label": cls.label,
        "installed": cls.installed(),
        "package": cls.package,
        "needs_key": cls.key_env is not None,
        "key_env": cls.key_env,
        "key_source": secret_source(cls.key_env) if cls.key_env else "n/a",
        "key_masked": masked(cls.key_env) if cls.key_env else "",
        "base_url": ai.base_urls.get(name) or cls.default_base_url,
        "supports_temperature": cls.supports_temperature,
        "model_examples": cls.model_examples,
    }
