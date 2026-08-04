from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from subtrans.cache import TranslationCache
from subtrans.engines.base import TranslationEngine, TranslationError
from subtrans.translator import Translator


class RecordingEngine(TranslationEngine):
    """Counts how much text actually reaches the backend."""

    name = "recording"
    max_items = 3
    max_chars = 1000
    concurrency = 2

    def __init__(self, settings=None, client=None, fail_on: str | None = None) -> None:
        super().__init__(settings or {}, client)
        self.calls: list[list[str]] = []
        self.fail_on = fail_on

    async def translate_batch(
        self, texts, target_lang, source_lang, context_before=None, context_after=None
    ):
        self.calls.append(list(texts))
        if self.fail_on and self.fail_on in texts:
            raise TranslationError("backend exploded")
        return [f"<{text}>" for text in texts]

    @property
    def total_lines_sent(self) -> int:
        return sum(len(call) for call in self.calls)


class GarblingEngine(TranslationEngine):
    """Mimics a small local model that mangles batches above a certain size.

    It is deterministic on purpose: at the low temperature these engines use, a
    repeat of the same request comes back just as broken, so only a differently
    sized request can recover.
    """

    name = "garbling"
    max_items = 8
    max_chars = 1000
    concurrency = 1

    def __init__(self, breaks_above: int = 4) -> None:
        super().__init__({}, None)
        self.breaks_above = breaks_above
        self.calls: list[list[str]] = []

    async def translate_batch(
        self, texts, target_lang, source_lang, context_before=None, context_after=None
    ):
        self.calls.append(list(texts))
        if len(texts) > self.breaks_above:
            return []  # what a real model does: answers, but drops the batch
        return [f"<{text}>" for text in texts]


class ContextEngine(TranslationEngine):
    name = "context"
    max_items = 2
    max_chars = 1000
    wants_context = True

    def __init__(self) -> None:
        super().__init__({}, None)
        self.seen: list[tuple[list[str], list[str], list[str]]] = []

    async def translate_batch(
        self, texts, target_lang, source_lang, context_before=None, context_after=None
    ):
        self.seen.append((list(context_before or []), list(texts), list(context_after or [])))
        return [text.upper() for text in texts]


@pytest.fixture
def cache(tmp_path: Path) -> TranslationCache:
    instance = TranslationCache(tmp_path / "cache.sqlite3", enabled=True)
    instance.open()
    yield instance
    instance.close()


@pytest.fixture
def no_cache(tmp_path: Path) -> TranslationCache:
    return TranslationCache(tmp_path / "unused.sqlite3", enabled=False)


class TestTranslator:
    async def test_translates_every_line(self, no_cache: TranslationCache) -> None:
        engine = RecordingEngine()
        result = await Translator(engine, no_cache).translate(["a", "b"], "cs", "en")

        assert result.texts == ["<a>", "<b>"]
        assert result.translated_count == 2

    async def test_chunks_respect_engine_limits(self, no_cache: TranslationCache) -> None:
        engine = RecordingEngine()
        texts = [f"line {n}" for n in range(7)]
        await Translator(engine, no_cache).translate(texts, "cs", "en")

        assert all(len(call) <= engine.max_items for call in engine.calls)
        assert engine.total_lines_sent == 7

    async def test_repeated_lines_are_sent_once(self, no_cache: TranslationCache) -> None:
        engine = RecordingEngine()
        texts = ["same", "other", "same", "same"]
        result = await Translator(engine, no_cache).translate(texts, "cs", "en")

        assert engine.total_lines_sent == 2
        assert result.texts == ["<same>", "<other>", "<same>", "<same>"]

    async def test_blank_lines_are_left_alone(self, no_cache: TranslationCache) -> None:
        engine = RecordingEngine()
        result = await Translator(engine, no_cache).translate(["", "  ", "real"], "cs", "en")

        assert engine.total_lines_sent == 1
        assert result.texts == ["", "  ", "<real>"]

    async def test_a_garbled_batch_is_split_rather_than_lost(
        self, no_cache: TranslationCache
    ) -> None:
        engine = GarblingEngine(breaks_above=4)
        texts = [f"line {n}" for n in range(8)]

        result = await Translator(engine, no_cache).translate(texts, "cs", "en")

        assert result.texts == [f"<line {n}>" for n in range(8)]
        assert result.failed_count == 0
        assert max(len(call) for call in engine.calls) == 8, "the big batch is tried first"
        assert min(len(call) for call in engine.calls) <= 4, "then halved until it works"

    async def test_splitting_stops_at_a_single_line(self, no_cache: TranslationCache) -> None:
        """A line the engine simply will not handle must not loop forever."""
        engine = GarblingEngine(breaks_above=0)
        texts = [f"line {n}" for n in range(4)]

        result = await Translator(engine, no_cache).translate(texts, "cs", "en")

        assert result.texts == texts, "untranslatable lines stay in the original"
        assert result.failed_count == 4
        assert all(len(call) >= 1 for call in engine.calls)

    async def test_a_healthy_engine_is_never_split(self, no_cache: TranslationCache) -> None:
        engine = GarblingEngine(breaks_above=99)
        texts = [f"line {n}" for n in range(8)]

        await Translator(engine, no_cache).translate(texts, "cs", "en")

        assert len(engine.calls) == 1, "no retries when the first answer is well formed"

    async def test_failed_chunk_falls_back_to_original(self, no_cache: TranslationCache) -> None:
        engine = RecordingEngine(fail_on="boom")
        result = await Translator(engine, no_cache).translate(["fine", "boom"], "cs", "en")

        assert result.failed_count >= 1
        assert result.errors
        # The healthy line still gets through and the broken one stays readable.
        assert "boom" in result.texts

    async def test_context_window_surrounds_each_chunk(self) -> None:
        engine = ContextEngine()
        texts = [f"l{n}" for n in range(6)]
        await Translator(engine, TranslationCache(Path("x"), enabled=False), context_lines=2).translate(
            texts, "cs", "en"
        )

        first_before, first_texts, first_after = engine.seen[0]
        assert first_before == []
        assert first_texts == ["l0", "l1"]
        assert first_after == ["l2", "l3"]

        second_before, second_texts, _ = engine.seen[1]
        assert second_before == ["l0", "l1"]
        assert second_texts == ["l2", "l3"]


class TestCaching:
    async def test_second_pass_hits_the_cache(self, cache: TranslationCache) -> None:
        engine = RecordingEngine()
        translator = Translator(engine, cache)

        first = await translator.translate(["a", "b"], "cs", "en")
        second = await translator.translate(["a", "b"], "cs", "en")

        assert first.texts == second.texts
        assert engine.total_lines_sent == 2
        assert second.cached_count == 2
        assert second.translated_count == 0

    async def test_changing_target_language_bypasses_cache(self, cache: TranslationCache) -> None:
        engine = RecordingEngine()
        translator = Translator(engine, cache)

        await translator.translate(["a"], "cs", "en")
        await translator.translate(["a"], "de", "en")

        assert engine.total_lines_sent == 2

    async def test_changing_engine_bypasses_cache(self, cache: TranslationCache) -> None:
        first_engine = RecordingEngine()
        await Translator(first_engine, cache).translate(["a"], "cs", "en")

        second_engine = RecordingEngine()
        second_engine.name = "different"
        await Translator(second_engine, cache).translate(["a"], "cs", "en")

        assert second_engine.total_lines_sent == 1

    async def test_failures_are_not_cached(self, cache: TranslationCache) -> None:
        broken = RecordingEngine(fail_on="boom")
        await Translator(broken, cache).translate(["boom"], "cs", "en")

        healthy = RecordingEngine()
        result = await Translator(healthy, cache).translate(["boom"], "cs", "en")

        assert result.texts == ["<boom>"]

    async def test_refresh_ignores_the_cache_and_retranslates(
        self, cache: TranslationCache
    ) -> None:
        engine = RecordingEngine()
        translator = Translator(engine, cache)

        await translator.translate(["a", "b"], "cs", "en")
        result = await translator.translate(["a", "b"], "cs", "en", refresh=True)

        assert engine.total_lines_sent == 4, "a refresh re-sends the lines it would have cached"
        assert result.translated_count == 2
        assert result.cached_count == 0

    async def test_refresh_overwrites_the_cached_line(self, cache: TranslationCache) -> None:
        first = RecordingEngine()
        await Translator(first, cache).translate(["a"], "cs", "en")

        # A different engine output stands in for a better second attempt.
        class BetterEngine(RecordingEngine):
            async def translate_batch(self, texts, *args, **kwargs):
                return [f"[fixed {text}]" for text in texts]

        better = BetterEngine()
        better.name = "recording"  # same variant, so it lands on the same cache key
        await Translator(better, cache).translate(["a"], "cs", "en", refresh=True)

        # A plain read now finds the improved translation, not the original one.
        reuse = await Translator(RecordingEngine(), cache).translate(["a"], "cs", "en")
        assert reuse.texts == ["[fixed a]"]
        assert reuse.cached_count == 1


class TestClearing:
    async def test_clear_empties_the_cache_and_reports_the_count(
        self, cache: TranslationCache
    ) -> None:
        await Translator(RecordingEngine(), cache).translate(["a", "b", "c"], "cs", "en")

        cleared = await cache.clear()

        assert cleared == 3
        assert (await cache.stats())["entries"] == 0

    async def test_clearing_forces_a_retranslation(self, cache: TranslationCache) -> None:
        engine = RecordingEngine()
        translator = Translator(engine, cache)

        await translator.translate(["a"], "cs", "en")
        await cache.clear()
        await translator.translate(["a"], "cs", "en")

        assert engine.total_lines_sent == 2, "the cleared line is translated afresh"

    async def test_clearing_a_disabled_cache_is_harmless(self, no_cache: TranslationCache) -> None:
        assert await no_cache.clear() == 0


class TestGoogleEngine:
    async def test_unescapes_entities_and_batches(self) -> None:
        from subtrans.engines.google import GoogleEngine

        seen: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            payload = __import__("json").loads(request.content)
            seen.append(payload)
            return httpx.Response(
                200,
                json={
                    "data": {
                        "translations": [
                            {"translatedText": f"{text} &#39;ok&#39;"} for text in payload["q"]
                        ]
                    }
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            engine = GoogleEngine({"api_key": "test-key"}, client)
            out = await engine.translate_batch(["hello"], "cs", "en")

        assert out == ["hello 'ok'"]
        assert seen[0]["target"] == "cs"
        assert seen[0]["source"] == "en"
        assert seen[0]["format"] == "text"

    async def test_missing_key_is_reported_clearly(self) -> None:
        from subtrans.engines.google import GoogleEngine

        with pytest.raises(TranslationError, match="API key"):
            GoogleEngine({}, None).validate()
