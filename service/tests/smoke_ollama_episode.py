"""Manual check: how long a whole episode takes on a local model.

The page hook gives up on a subtitle file after three minutes, so this answers
whether a local model can finish an episode before that.

    python tests/smoke_ollama_episode.py gemma2:9b 100
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from subtrans.cache import TranslationCache  # noqa: E402
from subtrans.engines import build_engine  # noqa: E402
from subtrans.translator import Translator  # noqa: E402

# Ordinary episode dialogue: short, plentiful, and full of pronouns.
SAMPLE = [
    "Are you sure about this?",
    "I don't have a choice anymore.",
    "The others are waiting at the bridge.",
    "You should have told me sooner.",
    "It's not that simple, and you know it.",
    "Get down!",
    "Everyone, fall back to the second line!",
    "I'm not leaving without you.",
    "That's the third time this week.",
    "He never came back from the mountain.",
]


async def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "translategemma:12b"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 100

    # Unique lines, so nothing is served from dedupe or cache.
    lines = [f"{SAMPLE[i % len(SAMPLE)]} ({i + 1})" for i in range(count)]

    with tempfile.TemporaryDirectory() as folder:
        cache = TranslationCache(Path(folder) / "cache.sqlite3")

        async with httpx.AsyncClient(timeout=600.0) as client:
            engine = build_engine("ollama", {"model": model}, client)
            if len(sys.argv) > 3:
                engine.max_items = int(sys.argv[3])
            translator = Translator(engine=engine, cache=cache)

            chunks = -(-count // engine.max_items)
            print(f"{model}: {count} lines, {chunks} chunks of {engine.max_items}, "
                  f"concurrency {engine.concurrency}\n")

            started = time.monotonic()
            result = await translator.translate(lines, "sk", "en")
            elapsed = time.monotonic() - started

    per_line = elapsed / count
    print(f"took {elapsed:.1f}s  ({per_line:.2f}s per line, {result.failed_count} failed)")

    for message in result.errors:
        print(f"  error: {message}")

    untouched = [line for line, out in zip(lines, result.texts) if line == out]
    print(f"  left in English: {len(untouched)}")

    for episode in (200, 300, 400):
        estimate = per_line * episode
        verdict = "OK" if estimate < 180 else "TIMES OUT"
        print(f"  {episode}-line episode -> {estimate / 60:.1f} min   {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
