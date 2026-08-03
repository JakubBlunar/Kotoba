"""Manual check: translate a few lines through a real local Ollama model.

Not part of the automated suite, since it needs Ollama running with a model.

    python tests/smoke_ollama.py qwen3.5:9b
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from subtrans import ollama  # noqa: E402
from subtrans.engines import build_engine  # noqa: E402
from subtrans.engines.base import TranslationError  # noqa: E402

LINES = [
    "I never thought I would see you again.",
    "The sword was forged in the fires of the old capital.",
    "Are you seriously telling me that was your plan?",
    "Please, you have to run. Don't look back.",
    "The captain ordered us to hold the gate until dawn.",
    "She's stronger than she looks, so don't underestimate her.",
]


async def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "qwen3.5:9b"

    state = ollama.status(None, model)
    print(f"installed={state.installed} running={state.running} model={state.model_present}")
    print(f"detail: {state.detail}\n")

    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0

    async with httpx.AsyncClient(timeout=seconds) as client:
        engine = build_engine("ollama", {"model": model}, client)
        try:
            translated = await engine.translate_batch(LINES, "sk", "en")
        except TranslationError as error:
            print(f"FAILED: {error}")
            return 1

    report = "\n".join(f"{source}\n  -> {result}\n" for source, result in zip(LINES, translated))
    print(report)

    # The Windows console mangles diacritics, so keep a readable copy too.
    out = Path(__file__).resolve().parent / f"ollama-{model.replace(':', '-')}.txt"
    out.write_text(f"model: {model}\n\n{report}", encoding="utf-8")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
