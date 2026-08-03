from __future__ import annotations

from typing import Any

import httpx

from .base import TranslationEngine, TranslationError
from .google import GoogleEngine
from .openai_compat import OllamaEngine, OpenAICompatibleEngine
from .pseudo import PseudoEngine

ENGINES: dict[str, type[TranslationEngine]] = {
    GoogleEngine.name: GoogleEngine,
    OpenAICompatibleEngine.name: OpenAICompatibleEngine,
    OllamaEngine.name: OllamaEngine,
    PseudoEngine.name: PseudoEngine,
}


def available_engines() -> list[str]:
    return sorted(ENGINES)


def build_engine(
    name: str,
    settings: dict[str, Any],
    client: httpx.AsyncClient,
) -> TranslationEngine:
    try:
        engine_class = ENGINES[name]
    except KeyError:
        raise TranslationError(
            f"unknown engine {name!r}; available: {', '.join(available_engines())}"
        ) from None

    engine = engine_class(settings, client)
    engine.validate()
    return engine


__all__ = [
    "ENGINES",
    "GoogleEngine",
    "OllamaEngine",
    "OpenAICompatibleEngine",
    "PseudoEngine",
    "TranslationEngine",
    "TranslationError",
    "available_engines",
    "build_engine",
]
