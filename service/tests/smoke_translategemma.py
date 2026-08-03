"""Manual check: is TranslateGemma usable through the batch protocol, or does it
need its own engine?

TranslateGemma is fine-tuned to answer with a bare translation and nothing else,
so asking it for a JSON batch may well fight the tuning. This compares both ways
of asking on the same lines.

    python tests/smoke_translategemma.py translategemma:12b
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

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

# The template the model card asks for, including the two blank lines.
NATIVE_PROMPT = (
    "You are a professional {source_name} ({source}) to {target_name} ({target}) "
    "translator. Your goal is to accurately convey the meaning and nuances of the "
    "original {source_name} text while adhering to {target_name} grammar, vocabulary, "
    "and cultural sensitivities.\nProduce only the {target_name} translation, without "
    "any additional explanations or commentary. Please translate the following "
    "{source_name} text into {target_name}:\n\n\n{text}"
)


async def native(client: httpx.AsyncClient, model: str, text: str) -> str:
    prompt = NATIVE_PROMPT.format(
        source_name="English", source="en", target_name="Slovak", target="sk", text=text
    )
    response = await client.post(
        "http://127.0.0.1:11434/v1/chat/completions",
        json={
            "model": model,
            "temperature": 0.1,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=300.0,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"].strip()


async def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "translategemma:12b"
    report = [f"model: {model}"]

    async with httpx.AsyncClient(timeout=300.0) as client:
        report.append("\n=== through the batch protocol we use today ===")
        engine = build_engine("ollama", {"model": model}, client)
        started = time.perf_counter()
        try:
            out = await engine.translate_batch(LINES, "sk", "en")
            report.append(f"took {time.perf_counter() - started:.1f}s for {len(LINES)} lines")
            for source, translated in zip(LINES, out):
                report.append(f"  {source}\n    -> {translated}")
        except TranslationError as error:
            report.append(f"FAILED after {time.perf_counter() - started:.1f}s: {error}")

        report.append("\n=== one line at a time, native prompt ===")
        started = time.perf_counter()
        results = await asyncio.gather(*(native(client, model, line) for line in LINES))
        report.append(f"took {time.perf_counter() - started:.1f}s for {len(LINES)} lines")
        for source, translated in zip(LINES, results):
            report.append(f"  {source}\n    -> {translated}")

    text = "\n".join(report)
    Path(__file__).resolve().parent.joinpath("translategemma.txt").write_text(
        text, encoding="utf-8"
    )
    print("written to tests/translategemma.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
