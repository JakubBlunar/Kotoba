from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from .cache import TranslationCache
from .engines import TranslationEngine
from .engines.base import MalformedResponse


@dataclass
class TranslationResult:
    texts: list[str]
    translated_count: int = 0
    cached_count: int = 0
    failed_count: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class _Chunk:
    indices: list[int]
    texts: list[str]


def _halve(chunk: _Chunk) -> tuple[_Chunk, _Chunk]:
    middle = len(chunk.texts) // 2
    return (
        _Chunk(indices=chunk.indices[:middle], texts=chunk.texts[:middle]),
        _Chunk(indices=chunk.indices[middle:], texts=chunk.texts[middle:]),
    )


class Translator:
    """Deduplicates, caches, chunks and parallelises work on behalf of an engine."""

    def __init__(
        self,
        engine: TranslationEngine,
        cache: TranslationCache,
        context_lines: int = 4,
    ) -> None:
        self.engine = engine
        self.cache = cache
        self.context_lines = context_lines

    @property
    def variant(self) -> str:
        model = self.engine.settings.get("model")
        return f"{self.engine.name}:{model}" if model else self.engine.name

    async def translate(
        self,
        texts: list[str],
        target_lang: str,
        source_lang: str | None,
        refresh: bool = False,
    ) -> TranslationResult:
        result = TranslationResult(texts=list(texts))
        if not texts:
            return result

        # A retry asks for a fresh attempt, so the cache is skipped on the way in
        # but still written on the way out, replacing the lines that were wrong.
        known = (
            {}
            if refresh
            else await self.cache.get_many(self.variant, source_lang, target_lang, texts)
        )

        pending: dict[str, int] = {}
        for index, text in enumerate(texts):
            if not text.strip():
                continue
            if text in known:
                result.texts[index] = known[text]
                result.cached_count += 1
            elif text not in pending:
                pending[text] = index

        if not pending:
            return result

        chunks = self._build_chunks(pending)
        semaphore = asyncio.Semaphore(max(1, self.engine.concurrency))

        async def run(chunk: _Chunk) -> tuple[_Chunk, list[str] | None, str | None]:
            async with semaphore:
                try:
                    return chunk, await self._translate_resilient(
                        chunk, texts, target_lang, source_lang
                    ), None
                except Exception as exc:
                    return chunk, None, str(exc)

        fresh: dict[str, str] = {}
        for chunk, translated, error in await asyncio.gather(*(run(c) for c in chunks)):
            if translated is None:
                result.failed_count += len(chunk.texts)
                if error and error not in result.errors:
                    result.errors.append(error)
                continue
            for source, output in zip(chunk.texts, translated):
                fresh[source] = output

        # A failed chunk leaves its lines in the original language rather than
        # blanking them, so a partial outage still beats no subtitles at all.
        for index, text in enumerate(texts):
            if text in fresh:
                result.texts[index] = fresh[text]

        result.translated_count = sum(
            1 for text in texts if text in fresh
        )
        await self.cache.put_many(self.variant, source_lang, target_lang, fresh)
        return result

    def _build_chunks(self, pending: dict[str, int]) -> list[_Chunk]:
        chunks: list[_Chunk] = []
        current = _Chunk(indices=[], texts=[])
        size = 0

        for text, index in pending.items():
            too_many = len(current.texts) >= self.engine.max_items
            too_long = size + len(text) > self.engine.max_chars and current.texts
            if too_many or too_long:
                chunks.append(current)
                current = _Chunk(indices=[], texts=[])
                size = 0
            current.indices.append(index)
            current.texts.append(text)
            size += len(text)

        if current.texts:
            chunks.append(current)
        return chunks

    async def _translate_resilient(
        self,
        chunk: _Chunk,
        all_texts: list[str],
        target_lang: str,
        source_lang: str | None,
    ) -> list[str]:
        """Translate a chunk, halving it when the engine garbles the batch.

        Repeating the identical request is useless at the low temperature these
        engines run at: the model returns the same broken answer. Asking for
        fewer lines is a different request, and small models cope with it.
        """
        try:
            return await self._translate_chunk(chunk, all_texts, target_lang, source_lang)
        except MalformedResponse:
            if len(chunk.texts) <= 1:
                raise

        left, right = _halve(chunk)
        return await self._translate_resilient(
            left, all_texts, target_lang, source_lang
        ) + await self._translate_resilient(right, all_texts, target_lang, source_lang)

    async def _translate_chunk(
        self,
        chunk: _Chunk,
        all_texts: list[str],
        target_lang: str,
        source_lang: str | None,
    ) -> list[str]:
        before: list[str] = []
        after: list[str] = []

        if self.engine.wants_context and self.context_lines > 0:
            first, last = chunk.indices[0], chunk.indices[-1]
            before = all_texts[max(0, first - self.context_lines) : first]
            after = all_texts[last + 1 : last + 1 + self.context_lines]

        translated = await self.engine.translate_batch(
            chunk.texts, target_lang, source_lang, before, after
        )

        if len(translated) != len(chunk.texts):
            raise MalformedResponse(
                f"engine returned {len(translated)} results for {len(chunk.texts)} inputs"
            )
        return translated
