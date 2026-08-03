from __future__ import annotations

from .base import Extraction, SubtitleFormat
from .json3 import Json3Format
from .subrip import SubRipFormat
from .substation import SubStationFormat
from .webvtt import WebVTTFormat

# Ordered by how confidently each format identifies itself: the ones with an
# unambiguous magic header get first refusal.
FORMATS: tuple[SubtitleFormat, ...] = (
    WebVTTFormat(),
    SubStationFormat(),
    Json3Format(),
    SubRipFormat(),
)

_BY_NAME = {fmt.name: fmt for fmt in FORMATS}


class UnknownFormatError(ValueError):
    pass


def get_format(name: str) -> SubtitleFormat:
    try:
        return _BY_NAME[name]
    except KeyError:
        raise UnknownFormatError(f"unknown subtitle format {name!r}") from None


def detect(content: str, url: str = "", content_type: str = "") -> SubtitleFormat:
    for fmt in FORMATS:
        try:
            if fmt.sniff(content, url, content_type.lower()):
                return fmt
        except Exception:
            continue
    raise UnknownFormatError("content does not look like a supported subtitle format")


def looks_like_subtitle(content: str, url: str = "", content_type: str = "") -> bool:
    try:
        detect(content, url, content_type)
    except UnknownFormatError:
        return False
    return True


__all__ = [
    "Extraction",
    "FORMATS",
    "SubtitleFormat",
    "UnknownFormatError",
    "detect",
    "get_format",
    "looks_like_subtitle",
]
