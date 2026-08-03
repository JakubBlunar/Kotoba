from __future__ import annotations

from .base import Extraction
from .cueblocks import extract_cues, rebuild_cues


class WebVTTFormat:
    name = "vtt"

    def sniff(self, content: str, url: str, content_type: str) -> bool:
        if content.lstrip("\ufeff").startswith("WEBVTT"):
            return True
        if "text/vtt" in content_type:
            return True
        return url.split("?", 1)[0].endswith(".vtt")

    def extract(self, content: str) -> Extraction:
        return extract_cues(content, self.name)

    def rebuild(
        self,
        extraction: Extraction,
        translations: list[str],
        dual: bool,
        dual_order: str,
    ) -> str:
        return rebuild_cues(extraction, translations, dual, dual_order)
