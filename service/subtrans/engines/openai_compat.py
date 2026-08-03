"""Any OpenAI-compatible chat endpoint: OpenAI, Gemini's compat layer, OpenRouter, Ollama, LM Studio."""

from __future__ import annotations

import json
import re

import httpx

from .base import MalformedResponse, TranslationEngine, TranslationError

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)

SYSTEM_PROMPT = (
    "You translate subtitles for film and television, most often anime.\n"
    "\n"
    "The user message is a JSON object with these keys:\n"
    "- \"lines\": the {count} strings you must translate, in order.\n"
    "- \"preceding_context\" and \"following_context\": nearby dialogue, provided "
    "only so you can tell who is speaking and choose the right grammatical gender "
    "and level of formality. They are NOT part of the job: never translate them, "
    "and never let them appear in your answer.\n"
    "\n"
    "Rules:\n"
    "- Reply with a JSON object of the form {{\"lines\": [...]}} holding exactly "
    "{count} strings, one for each entry of \"lines\", in the same order.\n"
    "- Translate line by line. Never merge, split, reorder, drop or add lines.\n"
    "- Keep the register of the original: casual speech stays casual.\n"
    "- Leave names, honorifics and interjections alone unless the target language "
    "has a genuine equivalent.\n"
    "- Preserve any newline characters inside a line.\n"
    "- If a line cannot be translated, repeat it unchanged rather than omitting it."
    "- Do not translate names of characters, names of places."
)


class OpenAICompatibleEngine(TranslationEngine):
    name = "openai"

    max_items = 40
    max_chars = 3000
    concurrency = 3
    wants_context = True

    default_base_url = "https://api.openai.com/v1"
    default_model = "gpt-4o-mini"

    @property
    def base_url(self) -> str:
        return str(self.settings.get("base_url") or self.default_base_url).rstrip("/")

    @property
    def model(self) -> str:
        return str(self.settings.get("model") or self.default_model)

    @property
    def requires_key(self) -> bool:
        return True

    def validate(self) -> None:
        if self.requires_key and not self.settings.get("api_key"):
            raise TranslationError(
                f"{self.name} engine needs an API key. Set engines.{self.name}.api_key "
                "in config.toml or the matching SUBTRANS_* environment variable."
            )

    def unreachable_message(self) -> str:
        return f"Nothing is answering at {self.base_url}."

    def timeout_message(self) -> str:
        return f"{self.model} did not answer in time."

    def describe_failure(self, response: httpx.Response) -> str:
        return (
            f"{self.name} translation failed with HTTP {response.status_code}: "
            f"{response.text[:200]}"
        )

    async def translate_batch(
        self,
        texts: list[str],
        target_lang: str,
        source_lang: str | None,
        context_before: list[str] | None = None,
        context_after: list[str] | None = None,
    ) -> list[str]:
        user_payload = {
            "target_language": target_lang,
            "source_language": source_lang or "auto",
            "preceding_context": context_before or [],
            "lines": texts,
            "following_context": context_after or [],
        }

        headers = {"Content-Type": "application/json"}
        if key := self.settings.get("api_key"):
            headers["Authorization"] = f"Bearer {key}"

        try:
            response = await self.client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json={
                    "model": self.model,
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT.format(count=len(texts))},
                        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                    ],
                },
            )
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise TranslationError(self.unreachable_message()) from exc
        except httpx.TimeoutException as exc:
            raise TranslationError(self.timeout_message()) from exc

        if response.status_code != 200:
            raise TranslationError(self.describe_failure(response))

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise MalformedResponse(f"{self.name} returned an unexpected response shape") from exc

        lines = _parse_lines(content)
        if len(lines) != len(texts):
            raise MalformedResponse(
                f"{self.name} returned {len(lines)} lines for {len(texts)} inputs"
            )

        # Models sometimes pad a line with spaces; subtitles should not inherit that.
        return [line.strip() for line in lines]


class OllamaEngine(OpenAICompatibleEngine):
    name = "ollama"

    # A local model is usually the only thing on the GPU, so serialise the work.
    concurrency = 1
    max_items = 25

    default_base_url = "http://127.0.0.1:11434/v1"

    # Chosen for European languages: it keeps grammatical gender and case straight
    # where similarly sized models invent words. Must be a plain instruct model,
    # since a reasoning one stalls against the JSON the prompt asks for.
    default_model = "translategemma:12b"

    @property
    def requires_key(self) -> bool:
        return False

    def unreachable_message(self) -> str:
        return (
            "Ollama is not running. Open the Kotoba app and press "
            "Start Ollama, or switch the translator back to Google."
        )

    def timeout_message(self) -> str:
        return (
            f"{self.model} took too long to answer. Reasoning models think before "
            "replying, which is far too slow for subtitles: pick a plain instruct "
            "model, or switch the translator back to Google."
        )

    def describe_failure(self, response: httpx.Response) -> str:
        body = response.text[:300].lower()
        if response.status_code == 404 and ("not found" in body or "pull" in body):
            return (
                f"The model {self.model} has not been downloaded yet. Open the "
                "Kotoba app and press Download model."
            )
        return super().describe_failure(response)


def _parse_lines(content: str) -> list[str]:
    cleaned = _FENCE_RE.sub("", content).strip()
    try:
        parsed = json.loads(cleaned)
    except ValueError as exc:
        raise TranslationError("model did not return valid JSON") from exc

    if isinstance(parsed, list):
        candidate = parsed
    elif isinstance(parsed, dict):
        candidate = next(
            (value for value in parsed.values() if isinstance(value, list)),
            None,
        )
        if candidate is None:
            raise TranslationError("model returned an object with no array of lines")
    else:
        raise TranslationError("model returned neither an array nor an object")

    return ["" if item is None else str(item) for item in candidate]
