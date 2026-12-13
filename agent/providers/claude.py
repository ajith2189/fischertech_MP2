"""
Anthropic Claude adapter (package: anthropic).

Notes for current Claude models (Opus 5.5 / Sonnet 5.5 / Haiku 5.5 / Fable):
  - temperature/top_p are rejected (400), so they are never sent.
  - thinking is adaptive by default; depth is set with output_config.effort
    (Opus 5.5 defaults to 'medium', so we always send the configured effort).
  - the SDK retries 429/5xx itself (max_retries), so the agent does not retry again.
  - streaming is used so long answers do not hit HTTP timeouts.
"""

from . import register
from .base import (AUTH, BAD_MODEL, BAD_REQUEST, NETWORK, RATE_LIMIT, REFUSED, TIMEOUT, UNAVAILABLE, UNKNOWN,
                   LLMError, LLMRequest, LLMResponse, Provider, timer)


@register
class ClaudeProvider(Provider):
    name = "claude"
    label = "Anthropic Claude"
    package = "anthropic"
    import_name = "anthropic"
    key_env = "ANTHROPIC_API_KEY"
    sdk_retries = True
    supports_temperature = False
    model_examples = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]

    def _client(self, timeout_s: float, retries: int):
        import anthropic
        return anthropic.Anthropic(api_key=self.api_key, timeout=timeout_s, max_retries=retries)

    def _error(self, e: Exception) -> LLMError:
        import anthropic
        msg = getattr(e, "message", None) or str(e)
        if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return LLMError(AUTH, self.name, msg)
        if isinstance(e, anthropic.NotFoundError):
            return LLMError(BAD_MODEL, self.name, msg)
        if isinstance(e, anthropic.RateLimitError):
            ra = e.response.headers.get("retry-after") if getattr(e, "response", None) else None
            return LLMError(RATE_LIMIT, self.name, msg, retry_after=float(ra) if ra and ra.isdigit() else None)
        if isinstance(e, anthropic.BadRequestError):
            return LLMError(BAD_REQUEST, self.name, msg)
        if isinstance(e, anthropic.APIStatusError):
            return LLMError(UNAVAILABLE if (e.status_code or 0) >= 500 else BAD_REQUEST, self.name, msg)
        if isinstance(e, anthropic.APITimeoutError):           # subclass of APIConnectionError: check first
            return LLMError(TIMEOUT, self.name, msg)
        if isinstance(e, anthropic.APIConnectionError):
            return LLMError(NETWORK, self.name, msg)
        return LLMError(UNKNOWN, self.name, f"{type(e).__name__}: {msg}")

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.check_ready()
        start = timer()
        try:
            client = self._client(req.timeout_s, req.retries)
            with client.messages.stream(
                model=req.model,
                max_tokens=req.max_output_tokens or 32000,
                system=req.system,
                messages=[{"role": "user", "content": req.prompt}],
                output_config={"effort": req.options.get("claude_effort", "high")},
            ) as stream:
                msg = stream.get_final_message()
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None
        if msg.stop_reason == "refusal":
            details = getattr(msg, "stop_details", None)
            raise LLMError(REFUSED, self.name, f"declined ({getattr(details, 'category', None)})")
        text = "".join(b.text for b in msg.content if b.type == "text")
        return LLMResponse(text=text, provider=self.name, model=msg.model, seconds=timer() - start,
                           input_tokens=msg.usage.input_tokens, output_tokens=msg.usage.output_tokens,
                           stop_reason=msg.stop_reason)

    def stream(self, req: LLMRequest):
        self.check_ready()
        try:
            client = self._client(req.timeout_s, req.retries)
            with client.messages.stream(
                model=req.model,
                max_tokens=req.max_output_tokens or 32000,
                system=req.system,
                messages=[{"role": "user", "content": req.prompt}],
                output_config={"effort": req.options.get("claude_effort", "high")},
            ) as stream:
                yield from stream.text_stream
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None

    def list_models(self) -> list[str]:
        self.check_ready()
        try:
            return sorted(m.id for m in self._client(30, 1).models.list())
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None
