"""Advanced SubStation Alpha (.ass/.ssa), the format most fansub releases and Crunchyroll use."""

from __future__ import annotations

import re

from .base import Extraction, Span, combine, iter_lines, splice

_OVERRIDE_RE = re.compile(r"\{[^{}]*\}")
_LEADING_OVERRIDE_RE = re.compile(r"^((?:\{[^{}]*\})+)")
_HARD_BREAK_RE = re.compile(r"\\N", re.IGNORECASE)

# \p1 switches the renderer into vector-drawing mode and \k marks karaoke timing.
# Both carry coordinates or syllable splits rather than prose, so they are left alone.
_UNTRANSLATABLE_RE = re.compile(r"\\(?:p[1-9]|k[fo]?\d)")


class SubStationFormat:
    name = "ass"

    def sniff(self, content: str, url: str, content_type: str) -> bool:
        head = content.lstrip("\ufeff").lstrip()
        if head.startswith("[Script Info]") or head.startswith("[script info]"):
            return True
        if "[V4+ Styles]" in content or "[V4 Styles]" in content:
            return True
        return url.split("?", 1)[0].endswith((".ass", ".ssa"))

    def extract(self, content: str) -> Extraction:
        spans: list[Span] = []
        texts: list[str] = []
        text_field = 9
        in_events = False

        for offset, line, _ in iter_lines(content):
            stripped = line.strip()

            if stripped.startswith("["):
                in_events = stripped.lower() == "[events]"
                continue
            if not in_events:
                continue

            if stripped.lower().startswith("format:"):
                fields = [f.strip().lower() for f in stripped.split(":", 1)[1].split(",")]
                if "text" in fields:
                    text_field = fields.index("text")
                continue

            if not stripped.lower().startswith("dialogue:"):
                continue

            body_start = offset + line.index(":") + 1
            body = line[line.index(":") + 1 :]

            parts = body.split(",", text_field)
            if len(parts) <= text_field:
                continue

            raw = parts[text_field]
            if _UNTRANSLATABLE_RE.search(raw):
                continue

            start = body_start + len(body) - len(raw)
            prefix, plain = _split_text(raw)
            if not plain.strip():
                continue

            spans.append(Span(start=start, end=start + len(raw), prefix=prefix, original=plain))
            texts.append(plain)

        return Extraction(texts=texts, state={"content": content, "spans": spans}, format=self.name)

    def rebuild(
        self,
        extraction: Extraction,
        translations: list[str],
        dual: bool,
        dual_order: str,
    ) -> str:
        content: str = extraction.state["content"]
        spans: list[Span] = extraction.state["spans"]

        replacements = []
        for span, translated in zip(spans, translations):
            merged = combine(translated, span.original, dual, dual_order, newline="\n")
            replacements.append(span.prefix + merged.replace("\n", r"\N"))

        return splice(content, spans, replacements)


def _split_text(raw: str) -> tuple[str, str]:
    """Return the leading override block (positioning, style) and the readable text."""
    leading = _LEADING_OVERRIDE_RE.match(raw)
    prefix = leading.group(1) if leading else ""
    body = raw[len(prefix) :]

    body = _OVERRIDE_RE.sub("", body)
    body = _HARD_BREAK_RE.sub("\n", body)
    body = body.replace(r"\h", " ")
    return prefix, body
