from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import httpx


class TranslationError(RuntimeError):
    pass


class MalformedResponse(TranslationError):
    """The backend answered, but not with the batch that was asked for.

    Small local models do this at random: a truncated list, or nothing at all.
    Asking again usually works, which is what separates this from the errors
    that would fail identically every time.
    """


class TranslationEngine(ABC):
    """One backend for turning a list of strings into a list of translated strings.

    Implementations only handle a single request's worth of text. Deduplication,
    caching, chunking and concurrency all live in `subtrans.translator`, so adding
    a backend means writing `translate_batch` and nothing else.
    """

    name: str = "base"

    #: Upper bounds for a single request, used to chunk the work.
    max_items: int = 100
    max_chars: int = 4500

    #: How many chunks may be in flight at once.
    concurrency: int = 4

    #: Whether the backend benefits from seeing neighbouring dialogue.
    wants_context: bool = False

    def __init__(self, settings: dict[str, Any], client: httpx.AsyncClient) -> None:
        self.settings = settings
        self.client = client

    def validate(self) -> None:
        """Raise if the engine is missing configuration it cannot run without."""

    @abstractmethod
    async def translate_batch(
        self,
        texts: list[str],
        target_lang: str,
        source_lang: str | None,
        context_before: list[str] | None = None,
        context_after: list[str] | None = None,
    ) -> list[str]:
        """Translate `texts`, returning exactly as many strings as were given."""
