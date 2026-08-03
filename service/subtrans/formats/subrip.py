from __future__ import annotations

import re

from .base import Extraction
from .cueblocks import extract_cues, rebuild_cues

_SRT_TIMING_RE = re.compile(r"^\s*\d+\s*\r?\n\s*[\d:,.]+\s*-->", re.MULTILINE)


class SubRipFormat:
    name = "srt"

    def sniff(self, content: str, url: str, content_type: str) -> bool:
        if content.lstrip("\ufeff").startswith("WEBVTT"):
            return False
        if _SRT_TIMING_RE.search(content):
            return True
        if "subrip" in content_type:
            return True
        return url.split("?", 1)[0].endswith(".srt")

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
