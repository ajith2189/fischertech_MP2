"""
providers - AI provider adapters behind one interface (see base.py).

Every module in this folder is imported automatically, so a new adapter file
with @register is enough to add a provider.
"""

import importlib
import pkgutil

from .base import LLMError, LLMRequest, LLMResponse, Provider

REGISTRY: dict[str, type[Provider]] = {}


def register(cls: type[Provider]) -> type[Provider]:
    if not cls.name or cls.name in REGISTRY:
        raise ValueError(f"provider name missing or duplicate: {cls.name!r}")
    REGISTRY[cls.name] = cls
    return cls


def get_provider_class(name: str) -> type[Provider]:
    if name not in REGISTRY:
        raise LLMError("bad_request", name, f"unknown provider; known: {', '.join(REGISTRY)}")
    return REGISTRY[name]


for _mod in pkgutil.iter_modules(__path__):
    if _mod.name != "base":
        importlib.import_module(f"{__name__}.{_mod.name}")

__all__ = ["REGISTRY", "register", "get_provider_class", "LLMError", "LLMRequest", "LLMResponse", "Provider"]
