from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Protocol, runtime_checkable

TRANSLATED_FIRST = "translated_first"
ORIGINAL_FIRST = "original_first"


@dataclass
class Extraction:
    """Plain text pulled out of a subtitle file, plus what the format needs to put it back."""

    texts: list[str]
    state: Any = None
    format: str = ""


@runtime_checkable
class SubtitleFormat(Protocol):
    name: str

    def sniff(self, content: str, url: str, content_type: str) -> bool: ...

    def extract(self, content: str) -> Extraction: ...

    def rebuild(
        self,
        extraction: Extraction,
        translations: list[str],
        dual: bool,
        dual_order: str,
    ) -> str: ...


@dataclass
class Span:
    """Half-open [start, end) character range in the source document."""

    start: int
    end: int
    prefix: str = ""
    suffix: str = ""
    original: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def iter_lines(content: str) -> Iterator[tuple[int, str, int]]:
    """Yield (offset, line without its terminator, length including terminator)."""
    offset = 0
    for raw in content.splitlines(keepends=True):
        yield offset, raw.rstrip("\r\n"), len(raw)
        offset += len(raw)


def splice(content: str, spans: list[Span], replacements: list[str]) -> str:
    """Replace each span's range with its replacement, left to right."""
    if len(spans) != len(replacements):
        raise ValueError(f"got {len(replacements)} replacements for {len(spans)} spans")

    out: list[str] = []
    cursor = 0
    for span, replacement in zip(spans, replacements):
        if span.start < cursor:
            raise ValueError("spans must be sorted and non-overlapping")
        out.append(content[cursor : span.start])
        out.append(replacement)
        cursor = span.end
    out.append(content[cursor:])
    return "".join(out)


def combine(translated: str, original: str, dual: bool, dual_order: str, newline: str = "\n") -> str:
    if not dual or not original.strip() or translated.strip() == original.strip():
        return translated
    if dual_order == ORIGINAL_FIRST:
        first, second = original, translated
    else:
        first, second = translated, original
    return f"{first}{newline}{second}"
