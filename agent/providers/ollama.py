"""
Ollama adapter (local models, no API key, nothing leaves the computer).
Talks to the Ollama REST API with 'requests' (already installed), so no extra package.
Needs Ollama running and a model pulled, e.g. 'ollama pull qwen2.5-coder:7b'.
"""

import json

from . import register
from .base import (BAD_MODEL, BAD_REQUEST, NETWORK, RATE_LIMIT, TIMEOUT, UNAVAILABLE, UNKNOWN,
                   LLMError, LLMRequest, LLMResponse, Provider, timer)


@register
class OllamaProvider(Provider):
    name = "ollama"
    label = "Ollama (local)"
    package = None
    import_name = "requests"
    key_env = None
    default_base_url = "http://localhost:11434"
    model_examples = ["qwen2.5-coder:7b", "llama3.1:8b"]

    def _post(self, path: str, body: dict, timeout_s: float, stream: bool = False):
        import requests
        try:
            r = requests.post(self.base_url.rstrip("/") + path, json=body, timeout=timeout_s, stream=stream)
        except requests.Timeout as e:
            raise LLMError(TIMEOUT, self.name, str(e)) from None
        except requests.ConnectionError as e:
            raise LLMError(NETWORK, self.name, f"Ollama not reachable at {self.base_url}: {e}") from None
        if r.status_code == 404:
            raise LLMError(BAD_MODEL, self.name, r.text[:300])
        if r.status_code == 429:
            ra = r.headers.get("Retry-After")
            raise LLMError(RATE_LIMIT, self.name, r.text[:300], retry_after=float(ra) if ra and ra.isdigit() else None)
        if r.status_code >= 500:
            raise LLMError(UNAVAILABLE, self.name, r.text[:300])
        if r.status_code >= 400:
            raise LLMError(BAD_REQUEST, self.name, r.text[:300])
        return r

    def _body(self, req: LLMRequest, stream: bool) -> dict:
        # Ollama's default context is only ~4k tokens: our prompt (machine description +
        # PLC_PRG) would be cut. Always set it explicitly (AI settings: ollama_num_ctx).
        options = {"num_ctx": int(req.options.get("ollama_num_ctx", 32768))}
        if req.temperature is not None:
            options["temperature"] = req.temperature
        if req.max_output_tokens:
            options["num_predict"] = req.max_output_tokens
        return {"model": req.model, "stream": stream, "options": options,
                "messages": [{"role": "system", "content": req.system},
                             {"role": "user", "content": req.prompt}]}

    def complete(self, req: LLMRequest) -> LLMResponse:
        start = timer()
        data = self._post("/api/chat", self._body(req, False), req.timeout_s).json()
        if "error" in data:
            raise LLMError(UNKNOWN, self.name, str(data["error"]))
        return LLMResponse(text=data.get("message", {}).get("content", ""), provider=self.name,
                           model=req.model, seconds=timer() - start,
                           input_tokens=data.get("prompt_eval_count"), output_tokens=data.get("eval_count"),
                           stop_reason=data.get("done_reason"))

    def stream(self, req: LLMRequest):
        r = self._post("/api/chat", self._body(req, True), req.timeout_s, stream=True)
        for line in r.iter_lines():
            if line:
                part = json.loads(line)
                if "error" in part:
                    raise LLMError(UNKNOWN, self.name, str(part["error"]))
                if part.get("message", {}).get("content"):
                    yield part["message"]["content"]

    def list_models(self) -> list[str]:
        import requests
        try:
            r = requests.get(self.base_url.rstrip("/") + "/api/tags", timeout=10)
            r.raise_for_status()
        except requests.RequestException as e:
            raise LLMError(NETWORK, self.name, f"Ollama not reachable at {self.base_url}: {e}") from None
        return sorted(m["name"] for m in r.json().get("models", []))
