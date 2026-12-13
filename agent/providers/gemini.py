"""Google Gemini adapter (package: google-genai)."""

from . import register
from .base import (AUTH, BAD_MODEL, BAD_REQUEST, NETWORK, RATE_LIMIT, TIMEOUT, UNAVAILABLE, UNKNOWN,
                   LLMError, LLMRequest, LLMResponse, Provider, timer)


@register
class GeminiProvider(Provider):
    name = "gemini"
    label = "Google Gemini"
    package = "google-genai"
    import_name = "google.genai"
    key_env = "GEMINI_API_KEY"
    model_examples = ["gemini-3.8-flash", "gemini-3.5-flash"]

    def _client(self, timeout_s: float):
        from google import genai
        from google.genai import types
        return genai.Client(api_key=self.api_key,
                            http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))

    def _config(self, req: LLMRequest, with_temperature: bool = True, with_thinking: bool = True):
        from google.genai import types
        level = req.options.get("gemini_thinking")
        level = None if level in (None, "", "default") else level
        return types.GenerateContentConfig(
            system_instruction=req.system,
            # Gemini 3.6+ ignores temperature and may reject it in future (see docs/RESEARCH.md)
            temperature=req.temperature if with_temperature else None,
            max_output_tokens=req.max_output_tokens or None,
            thinking_config=types.ThinkingConfig(thinking_level=level.upper())
            if level and with_thinking else None,
        )

    def _stream_once(self, client, req: LLMRequest, config):
        """Streamed request: the timeout applies to each piece, not the whole answer, so a long
        but progressing answer (e.g. a new state sequence) does not time out."""
        parts, last = [], None
        for chunk in client.models.generate_content_stream(model=req.model, contents=req.prompt, config=config):
            if chunk.text:
                parts.append(chunk.text)
            last = chunk
        return "".join(parts), last

    def _generate(self, req: LLMRequest):
        client = self._client(req.timeout_s)
        try:
            return self._stream_once(client, req, self._config(req))
        except Exception as e:  # noqa: BLE001
            err = self._error(e)
            msg = err.message.lower()
            if err.kind == BAD_REQUEST and "temperature" in msg and req.temperature is not None:
                return self._stream_once(client, req, self._config(req, with_temperature=False))
            if err.kind == BAD_REQUEST and "thinking" in msg:
                return self._stream_once(client, req, self._config(req, with_thinking=False))
            raise err from None

    def _error(self, e: Exception) -> LLMError:
        from google.genai import errors
        if isinstance(e, errors.APIError):
            code, msg = e.code or 0, str(e.message or e)
            if code in (401, 403) or "API key" in msg or "API_KEY" in msg:
                return LLMError(AUTH, self.name, msg)
            if code == 404:
                return LLMError(BAD_MODEL, self.name, msg)
            if code == 429:
                return LLMError(RATE_LIMIT, self.name, msg)
            if code in (408, 504):
                return LLMError(TIMEOUT, self.name, msg)
            if code >= 500:
                return LLMError(UNAVAILABLE, self.name, msg)
            return LLMError(BAD_REQUEST, self.name, msg)
        text = f"{type(e).__name__}: {e}"
        if "timed out" in text.lower() or "timeout" in type(e).__name__.lower():
            return LLMError(TIMEOUT, self.name, text)
        if "connect" in text.lower() or "10013" in text:
            return LLMError(NETWORK, self.name, text)
        return LLMError(UNKNOWN, self.name, text)

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.check_ready()
        start = timer()
        try:
            text, r = self._generate(req)
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001 - converted to one error type
            raise self._error(e) from None
        usage = getattr(r, "usage_metadata", None)            # the last piece carries the totals
        finish = r.candidates[0].finish_reason if r is not None and r.candidates else None
        # Gemini silently reroutes retired models: record the model that really answered
        used = getattr(r, "model_version", None) or req.model
        return LLMResponse(text=text, provider=self.name, model=used,
                           seconds=timer() - start,
                           input_tokens=getattr(usage, "prompt_token_count", None),
                           output_tokens=getattr(usage, "candidates_token_count", None),
                           stop_reason=str(finish) if finish else None)

    def stream(self, req: LLMRequest):
        self.check_ready()
        try:
            for chunk in self._client(req.timeout_s).models.generate_content_stream(
                    model=req.model, contents=req.prompt, config=self._config(req)):
                if chunk.text:
                    yield chunk.text
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None

    def list_models(self) -> list[str]:
        self.check_ready()
        try:
            models = []
            for m in self._client(30).models.list():
                actions = getattr(m, "supported_actions", None) or []
                if not actions or "generateContent" in actions:
                    models.append(m.name.removeprefix("models/"))
            return sorted(models)
        except Exception as e:  # noqa: BLE001
            raise self._error(e) from None
