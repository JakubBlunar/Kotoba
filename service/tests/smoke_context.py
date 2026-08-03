"""Manual check: does surrounding context make the model return the wrong count?

    python tests/smoke_context.py gemma2:9b
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from subtrans.engines import build_engine  # noqa: E402
from subtrans.engines.base import TranslationError  # noqa: E402

LINES = [
    "I never thought it would end like this.",
    "Don't worry about me. Just keep going.",
    "You have gotten stronger since we last met.",
]

CASES = [
    ("3 lines, no context", LINES, [], []),
    ("1 line, no context", LINES[:1], [], []),
    ("1 line, context after", LINES[:1], [], LINES[1:]),
    ("1 line, context before", LINES[2:], LINES[:2], []),
    ("2 lines, context before", LINES[1:], LINES[:1], []),
]


async def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "translategemma:12b"
    report = [f"model: {model}"]

    async with httpx.AsyncClient(timeout=180.0) as client:
        engine = build_engine("ollama", {"model": model}, client)

        for label, texts, before, after in CASES:
            try:
                out = await engine.translate_batch(texts, "sk", "en", before, after)
                verdict = "OK" if len(out) == len(texts) else f"WRONG COUNT ({len(out)})"
                report.append(f"\n{label}: asked {len(texts)} -> {verdict}")
                for line in out:
                    report.append(f"    {line}")
            except TranslationError as error:
                report.append(f"\n{label}: asked {len(texts)} -> FAILED: {error}")

    text = "\n".join(report)
    print(text)
    out_file = Path(__file__).resolve().parent / "context-diagnosis.txt"
    out_file.write_text(text, encoding="utf-8")
    print(f"\nwritten to {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
