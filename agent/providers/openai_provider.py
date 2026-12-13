"""
OpenAI adapter (package: openai). Uses the Responses API.

The base URL can be changed in AI settings, so any OpenAI-compatible server
can be used too. Some reasoning models reject 'temperature': then the request
is sent once more without it.
"""

from . import register
from .base import (AUTH, BAD_MODEL, BAD_REQUEST, NETWORK, RATE_LIMIT, TIMEOUT, UNAVAILABLE, UNKNOWN,
                   LLMError, LLMRequest, LLMResponse, Provider, timer)


@register
class OpenAIProvider(Provider):
    name = "openai"
    label = "OpenAI"
    package = "openai"
    import_name = "openai"
    key_env = "OPENAI_API_KEY"
    sdk_retries = True
    model_examples = []   # load the live list in AI settings

    def _client(self, timeout_s: float, retries: int):
        import openai
        return openai.OpenAI(api_key=self.api_key, base_url=self.base_url or None,
                             timeout=timeout_s, max_retries=retries)

    def _error(self, e: Exception) -> LLMError:
        import openai
        msg = getattr(e, "message", None) or str(e)
        if isinstance(e, (openai.AuthenticationError, openai.PermissionDeniedError)):
            return LLMError(AUTH, self.name, msg)
        if isinstance(e, openai.NotFoundError):
            return LLMError(BAD_MODEL, self.name, msg)
        if isinstance(e, openai.RateLimitError):
            return LLMError(RATE_LIMIT, self.name, msg)
        if isinstance(e, openai.BadRequestError):
            return LLMError(BAD_REQUEST, self.name, msg)
        if isinstance(e, openai.APIStatusError):
            return LLMError(UNAVAILABLE if (e.status_code or 0) >= 500 else BAD_REQUEST, self.name, msg)
        if isinstance(e, openai.APITimeoutError):
            return LLMError(TIMEOUT, self.name, msg)
        if isinstance(e, openai.APIConnectionError):
            return LLMError(NETWORK, self.name, msg)
        return LLMError(UNKNOWN, self.name, f"{type(e).__name__}: {msg}")

    def _args(self, req: LLMRequest, with_temperature: bool) -> dict:
        args = {"model": req.model, "instructions": req.system, "input": req.prompt}
        if req.max_output_tokens:
            args["max_output_tokens"] = req.max_output_tokens
        if with_temperature and req.temperature is not None:
            args["temperature"] = req.temperature
        return args

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.check_ready()
        start = timer()
        client = self._client(req.timeout_s, req.retries)
        try:
            try:
                r = client.responses.create(**self._args(req, True))
            except Exception as e:  # noqa: BLE001
                err = self._error(e)
                if err.kind == BAD_REQUEST and "temperature" in err.message.lower():
                    r = client.responses.create(**self._args(req, False))
                else:
                    raise err from None
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None
        usage = getattr(r, "usage", None)
        return LLMResponse(text=r.output_text or "", provider=self.name, model=req.model,
                           seconds=timer() - start,
                           input_tokens=getattr(usage, "input_tokens", None),
                           output_tokens=getattr(usage, "output_tokens", None),
                           stop_reason=getattr(r, "status", None))

    def list_models(self) -> list[str]:
        self.check_ready()
        try:
            return sorted(m.id for m in self._client(30, 1).models.list())
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None
