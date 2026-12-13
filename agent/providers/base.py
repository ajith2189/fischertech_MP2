"""
providers/base.py - the common interface every AI provider adapter implements.

To add a provider: create providers/<name>.py with a Provider subclass decorated
with @register. Nothing else needs to change (the package finds it by itself).
"""

import importlib.util
import time
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field

# error kinds shared by all providers
AUTH, RATE_LIMIT, UNAVAILABLE, TIMEOUT, NETWORK, BAD_MODEL, BAD_REQUEST, REFUSED, NOT_INSTALLED, UNKNOWN = (
    "auth", "rate_limit", "unavailable", "timeout", "network", "bad_model", "bad_request",
    "refused", "not_installed", "unknown")
RETRYABLE = {RATE_LIMIT, UNAVAILABLE, TIMEOUT, NETWORK}

HINTS = {
    AUTH: "Check the API key in AI settings.",
    RATE_LIMIT: "Rate limit or quota reached. Wait, or use another model/provider.",
    UNAVAILABLE: "The provider is overloaded or down. Try again later or use the fallback.",
    TIMEOUT: "No answer in time. Raise the timeout or use a faster model.",
    NETWORK: "No connection. Check the internet (or the Ollama base URL). "
             "WinError 10013 = blocked by a firewall rule.",
    BAD_MODEL: "This model name does not exist for your key. Load the model list.",
    BAD_REQUEST: "The provider rejected the request (a parameter may not be supported by this model).",
    REFUSED: "The model declined the request.",
    NOT_INSTALLED: "The Python package for this provider is not installed.",
}


class LLMError(Exception):
    """One error type for all providers. Never contains the API key."""

    def __init__(self, kind: str, provider: str, message: str, retry_after: float | None = None):
        self.kind, self.provider, self.retry_after = kind, provider, retry_after
        self.message = message[:500]
        super().__init__(f"[{provider}] {kind}: {self.message}")

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE

    @property
    def hint(self) -> str:
        return HINTS.get(self.kind, "")


@dataclass
class LLMRequest:
    system: str
    prompt: str
    model: str
    temperature: float | None = None       # None = provider default / not sent
    max_output_tokens: int = 0             # 0 = provider default
    timeout_s: float = 180
    retries: int = 2                       # used by adapters whose SDK retries by itself
    options: dict = field(default_factory=dict)   # provider-specific (e.g. claude_effort)


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    seconds: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop_reason: str | None = None


class Provider(ABC):
    name: str = ""                 # id used in config, e.g. "gemini"
    label: str = ""                # shown in the GUI
    package: str | None = None     # pip package name (None = nothing to install)
    import_name: str | None = None # module to import for the availability check
    key_env: str | None = None     # env var / .env name of the API key (None = no key)
    default_base_url: str | None = None   # set for local servers (Ollama)
    sdk_retries: bool = False      # True = the SDK retries itself; the agent will not retry again
    supports_temperature: bool = True
    model_examples: list[str] = []        # shown as a hint only; the real list is loaded live

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = api_key
        self.base_url = base_url or self.default_base_url

    @classmethod
    def installed(cls) -> bool:
        return cls.import_name is None or importlib.util.find_spec(cls.import_name) is not None

    def check_ready(self) -> None:
        if not self.installed():
            raise LLMError(NOT_INSTALLED, self.name, f"pip install {self.package}")
        if self.key_env and not self.api_key:
            raise LLMError(AUTH, self.name, f"no API key ({self.key_env}) set")

    @abstractmethod
    def complete(self, req: LLMRequest) -> LLMResponse:
        """One full answer. Must raise LLMError (never a provider-specific error)."""

    def stream(self, req: LLMRequest) -> Iterator[str]:
        """Text pieces as they arrive. Default: the whole answer at once."""
        yield self.complete(req).text

    @abstractmethod
    def list_models(self) -> list[str]:
        """Model ids this key/server can use."""

    def test_connection(self, model: str, timeout_s: float = 60) -> LLMResponse:
        req = LLMRequest(system="You are a connection test.", prompt="Reply with the single word OK.",
                         model=model, temperature=None, max_output_tokens=2048, timeout_s=timeout_s,
                         retries=0, options={"claude_effort": "low"})
        return self.complete(req)


def timer() -> float:
    return time.perf_counter()
