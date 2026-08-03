"""A no-network engine so the whole pipeline can be exercised without any API key."""

from __future__ import annotations

from .base import TranslationEngine


class PseudoEngine(TranslationEngine):
    name = "pseudo"

    max_items = 500
    max_chars = 100_000

    async def translate_batch(
        self,
        texts: list[str],
        target_lang: str,
        source_lang: str | None,
        context_before: list[str] | None = None,
        context_after: list[str] | None = None,
    ) -> list[str]:
        return [f"[{target_lang}] {text}" for text in texts]
