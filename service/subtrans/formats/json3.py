"""YouTube's json3 timedtext payload."""

from __future__ import annotations

import json

from .base import Extraction, combine


class Json3Format:
    name = "json3"

    def sniff(self, content: str, url: str, content_type: str) -> bool:
        if "timedtext" not in url and "json" not in content_type:
            return False
        head = content.lstrip()[:200]
        if not head.startswith("{"):
            return False
        return '"events"' in content[:4096]

    def extract(self, content: str) -> Extraction:
        document = json.loads(content)
        events = document.get("events", [])

        indices: list[int] = []
        texts: list[str] = []
        for position, event in enumerate(events):
            segments = event.get("segs")
            if not segments:
                continue
            joined = "".join(segment.get("utf8", "") for segment in segments)
            if not joined.strip():
                continue
            indices.append(position)
            texts.append(joined)

        return Extraction(
            texts=texts,
            state={"document": document, "indices": indices, "originals": list(texts)},
            format=self.name,
        )

    def rebuild(
        self,
        extraction: Extraction,
        translations: list[str],
        dual: bool,
        dual_order: str,
    ) -> str:
        document = extraction.state["document"]
        indices: list[int] = extraction.state["indices"]
        originals: list[str] = extraction.state["originals"]
        events = document.get("events", [])

        for position, original, translated in zip(indices, originals, translations):
            merged = combine(translated, original, dual, dual_order)
            events[position]["segs"] = [{"utf8": merged}]

        return json.dumps(document, ensure_ascii=False, separators=(",", ":"))
