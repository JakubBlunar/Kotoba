"""Shared machinery for WebVTT and SubRip, which differ only in headers and timing syntax."""

from __future__ import annotations

import re

from .base import Extraction, Span, combine, iter_lines, splice

# A cue payload may legitimately contain "<" so tags are matched conservatively.
_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_VOICE_RE = re.compile(r"^(<v[^>]*>)(.*)$", re.DOTALL)
_WRAPPED_RE = re.compile(r"^<([a-zA-Z]+)(?:\s[^>]*)?>(.*)</\1>$", re.DOTALL)


def find_payload_spans(content: str) -> list[Span]:
    """Locate the text of every cue: the lines between a timing line and the next blank line."""
    lines = list(iter_lines(content))
    spans: list[Span] = []
    index = 0

    while index < len(lines):
        _, text, _ = lines[index]
        if "-->" not in text:
            index += 1
            continue

        start: int | None = None
        end: int | None = None
        cursor = index + 1
        while cursor < len(lines) and lines[cursor][1].strip():
            offset, line, _ = lines[cursor]
            if start is None:
                start = offset
            end = offset + len(line)
            cursor += 1

        if start is not None and end is not None:
            spans.append(Span(start=start, end=end))
        index = cursor

    return spans


def strip_markup(raw: str) -> tuple[str, str, str]:
    """Split cue markup into (prefix, plain text, suffix) so styling survives translation."""
    voice = _VOICE_RE.match(raw)
    if voice:
        prefix, rest = voice.group(1), voice.group(2)
        return prefix, _TAG_RE.sub("", rest), ""

    wrapped = _WRAPPED_RE.match(raw)
    if wrapped and "<" not in wrapped.group(2):
        tag = wrapped.group(1)
        return f"<{tag}>", wrapped.group(2), f"</{tag}>"

    return "", _TAG_RE.sub("", raw), ""


def extract_cues(content: str, format_name: str) -> Extraction:
    spans = find_payload_spans(content)
    texts: list[str] = []

    for span in spans:
        raw = content[span.start : span.end]
        prefix, plain, suffix = strip_markup(raw)
        span.prefix, span.suffix, span.original = prefix, suffix, raw
        texts.append(plain)

    return Extraction(texts=texts, state={"content": content, "spans": spans}, format=format_name)


def rebuild_cues(
    extraction: Extraction,
    translations: list[str],
    dual: bool,
    dual_order: str,
) -> str:
    content: str = extraction.state["content"]
    spans: list[Span] = extraction.state["spans"]

    replacements = [
        combine(
            f"{span.prefix}{translated}{span.suffix}",
            span.original,
            dual,
            dual_order,
        )
        for span, translated in zip(spans, translations)
    ]
    return splice(content, spans, replacements)
