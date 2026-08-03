"""Cloud Translation v2 (Basic), which authenticates with a plain API key."""

from __future__ import annotations

import html

from .base import TranslationEngine, TranslationError

ENDPOINT = "https://translation.googleapis.com/language/translate/v2"


class GoogleEngine(TranslationEngine):
    name = "google"

    # v2 accepts 128 strings and 100KB per call, but Google recommends staying
    # near 5K characters because latency climbs with payload size.
    max_items = 100
    max_chars = 4500
    concurrency = 4

    def validate(self) -> None:
        if not self.settings.get("api_key"):
            raise TranslationError(
                "Google engine needs an API key. Set engines.google.api_key in "
                "config.toml or the SUBTRANS_GOOGLE_API_KEY environment variable."
            )

    async def translate_batch(
        self,
        texts: list[str],
        target_lang: str,
        source_lang: str | None,
        context_before: list[str] | None = None,
        context_after: list[str] | None = None,
    ) -> list[str]:
        payload: dict[str, object] = {
            "q": texts,
            "target": target_lang,
            "format": "text",
        }
        if source_lang:
            payload["source"] = source_lang

        response = await self.client.post(
            ENDPOINT,
            params={"key": self.settings["api_key"]},
            json=payload,
        )

        if response.status_code != 200:
            raise TranslationError(_describe_failure(response))

        translations = response.json().get("data", {}).get("translations", [])
        if len(translations) != len(texts):
            raise TranslationError(
                f"Google returned {len(translations)} translations for {len(texts)} inputs"
            )

        # Even with format=text the API escapes entities such as &#39; in its output.
        return [html.unescape(item.get("translatedText", "")) for item in translations]


def _describe_failure(response) -> str:
    try:
        error = response.json().get("error", {})
        message = error.get("message", response.text[:200])
    except ValueError:
        message = response.text[:200]

    if response.status_code == 403:
        return (
            f"Google rejected the request ({message}). Check that the Cloud "
            "Translation API is enabled for the project and that billing is on."
        )
    return f"Google translation failed with HTTP {response.status_code}: {message}"
