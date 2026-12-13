"""Find subtitle text for a local video and turn it into something we can translate.

VLC can play a subtitle file we hand it, but it will not give a plugin the text
of a track that is already inside the video. So the app reads that track itself:
a subtitle sitting next to the file, a text track inside a Matroska file, or,
if ffmpeg happens to be installed, whatever ffmpeg can turn into SubRip.

Picture subtitles (PGS, VobSub) and words burned into the image are not text.
There is nothing to translate until someone runs OCR, which this is not.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

SUBTITLE_SUFFIXES = {".srt": "srt", ".vtt": "vtt", ".ass": "ass", ".ssa": "ass"}

TEXT_CODECS = {"S_TEXT/UTF8", "S_TEXT/ASCII", "S_TEXT/ASS", "S_TEXT/SSA", "S_TEXT/WEBVTT"}
IMAGE_CODECS = {"S_HDMV/PGS", "S_VOBSUB", "S_DVBSUB"}

IMAGE_MESSAGE = (
    "The subtitle track inside this file is a picture format, such as PGS, not text. "
    "Kotoba translates text tracks (SRT or ASS) stored in the file."
)
NONE_MESSAGE = (
    "No text subtitle track was found inside this file. "
    "MKV files with an SRT or ASS track work directly. For anything else, install ffmpeg, "
    "or save the track as an .srt next to the video."
)

# Element ids, including the vint length marker, which is how Matroska writes them.
_EBML = 0x1A45DFA3
_SEGMENT = 0x18538067
_INFO = 0x1549A966
_TIMECODE_SCALE = 0x2AD7B1
_TRACKS = 0x1654AE6B
_TRACK_ENTRY = 0xAE
_TRACK_NUMBER = 0xD7
_TRACK_TYPE = 0x83
_CODEC_ID = 0x86
_CODEC_PRIVATE = 0x63A2
_LANGUAGE = 0x22B59C
_NAME = 0x536E
_CONTENT_ENCODINGS = 0x6D80
_CONTENT_ENCODING = 0x6240
_CONTENT_COMPRESSION = 0x5034
_COMP_ALGO = 0x4254
_COMP_SETTINGS = 0x4255
_CLUSTER = 0x1F43B675
_CLUSTER_TIMECODE = 0xE7
_SIMPLE_BLOCK = 0xA3
_BLOCK_GROUP = 0xA0
_BLOCK = 0xA1
_BLOCK_DURATION = 0x9B

_CONTAINERS = {
    _SEGMENT,
    _INFO,
    _TRACKS,
    _TRACK_ENTRY,
    _CONTENT_ENCODINGS,
    _CONTENT_ENCODING,
    _CONTENT_COMPRESSION,
    _CLUSTER,
    _BLOCK_GROUP,
}

_SUBTITLE_TRACK = 0x11
_DEFAULT_SCALE = 1_000_000  # nanoseconds; this value means timecodes are already in ms


class SubtitleLoadError(Exception):
    """The file is there, but there is no text subtitle we can translate."""


@dataclass
class LoadedSubtitle:
    content: str
    origin: str
    label: str


@dataclass
class _Track:
    number: int = 0
    is_subtitle: bool = False
    codec: str = ""
    language: str = ""
    name: str = ""
    private: bytes = b""
    compressed: bool = False
    compression_header: bytes = b""
    cues: list[tuple[int, int | None, str]] = field(default_factory=list)


@dataclass
class _Scan:
    tracks: dict[int, _Track] = field(default_factory=dict)
    drafting: _Track | None = None
    scale: int = _DEFAULT_SCALE
    cluster_ms: int = 0
    image_codecs: list[str] = field(default_factory=list)
    read_clusters: bool = False


def load_subtitles(path: Path, prefer_lang: str | None = None, track: int | None = None) -> LoadedSubtitle:
    """The best text subtitle for `path`.

    A file that is already a subtitle is used as-is. A video prefers a matching
    text track inside a Matroska container, then a sidecar file, then ffmpeg.
    """
    if not path.is_file():
        raise SubtitleLoadError("That file could not be found.")

    if path.suffix.lower() in SUBTITLE_SUFFIXES:
        return LoadedSubtitle(
            content=_read_text(path),
            origin="file",
            label=path.name,
        )

    image_only = False
    if _is_matroska(path):
        try:
            chosen = _choose_track(_read_matroska(path), prefer_lang, track)
        except SubtitleLoadError:
            raise
        except Exception:
            chosen = None
        if isinstance(chosen, _Track):
            content, _ext = _assemble(chosen)
            language = chosen.language or "unknown language"
            return LoadedSubtitle(
                content=content,
                origin="embedded",
                label=f"{chosen.codec} track ({language})",
            )
        if chosen == "image":
            image_only = True

    sidecar = _find_sidecar(path, prefer_lang)
    if sidecar is not None:
        return LoadedSubtitle(
            content=_read_text(sidecar),
            origin="sidecar",
            label=sidecar.name,
        )

    # The container was readable and its only subtitle tracks are pictures.
    # ffmpeg would be asked to convert those, which does not produce text.
    if image_only:
        raise SubtitleLoadError(IMAGE_MESSAGE)

    extracted = _ffmpeg_extract(path)
    if extracted is not None:
        return LoadedSubtitle(content=extracted, origin="ffmpeg", label="ffmpeg")

    raise SubtitleLoadError(NONE_MESSAGE)


def output_path(source: Path, lang: str, content: str) -> Path:
    """Where the translated file should be written, next to the video if we may."""
    ext = "ass" if content.lstrip("\ufeff").lstrip().lower().startswith("[script info]") else "srt"
    name = f"{source.stem}.kotoba.{lang}.{ext}"
    folder = source.parent if _can_write(source.parent) else _fallback_dir()
    return folder / name


def _fallback_dir() -> Path:
    from .paths import data_dir

    folder = data_dir() / "vlc-subtitles"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _can_write(folder: Path) -> bool:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".kotoba-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _find_sidecar(video: Path, prefer_lang: str | None) -> Path | None:
    found: list[Path] = []
    try:
        for candidate in video.parent.iterdir():
            if candidate.suffix.lower() not in SUBTITLE_SUFFIXES:
                continue
            if candidate.stem == video.stem or candidate.stem.startswith(video.stem + "."):
                found.append(candidate)
    except OSError:
        return None
    if not found:
        return None
    found.sort(key=lambda item: _language_rank(item.stem, prefer_lang))
    return found[0]


# Matroska writes languages as ISO 639-2 ("eng"); the app setting is ISO 639-1 ("en").
_ISO2 = {
    "en": "en", "eng": "en",
    "ja": "ja", "jpn": "ja",
    "cs": "cs", "ces": "cs", "cze": "cs",
    "sk": "sk", "slk": "sk", "slo": "sk",
    "de": "de", "deu": "de", "ger": "de",
    "fr": "fr", "fra": "fr", "fre": "fr",
    "es": "es", "spa": "es",
    "pt": "pt", "por": "pt",
    "it": "it", "ita": "it",
    "pl": "pl", "pol": "pl",
    "hu": "hu", "hun": "hu",
    "nl": "nl", "nld": "nl", "dut": "nl",
    "ru": "ru", "rus": "ru",
    "uk": "uk", "ukr": "uk",
    "zh": "zh", "zho": "zh", "chi": "zh",
    "ko": "ko", "kor": "ko",
    "sv": "sv", "swe": "sv",
    "da": "da", "dan": "da",
    "fi": "fi", "fin": "fi",
    "no": "no", "nor": "no",
    "ar": "ar", "ara": "ar",
}


def _codes_match(token: str, prefer: str) -> bool:
    token = token.lower()
    prefer = prefer.lower()
    if token == prefer:
        return True
    left = _ISO2.get(token)
    right = _ISO2.get(prefer)
    return bool(left and right and left == right)


def _language_rank(name: str, prefer_lang: str | None) -> tuple[int, str]:
    tokens = [part for part in name.lower().replace("_", ".").split(".") if part]
    prefer = (prefer_lang or "").lower()
    if prefer and any(_codes_match(token, prefer) for token in tokens):
        return (0, name.lower())
    if any(_codes_match(token, "en") for token in tokens):
        return (1, name.lower())
    return (2, name.lower())


def _ffmpeg_extract(path: Path) -> str | None:
    exe = shutil.which("ffmpeg")
    if exe is None:
        return None

    for codec, suffix in (("srt", ".srt"), ("ass", ".ass")):
        descriptor, name = tempfile.mkstemp(suffix=suffix)
        os.close(descriptor)
        temporary = Path(name)
        try:
            completed = subprocess.run(
                [exe, "-y", "-i", str(path), "-map", "0:s:0", "-c:s", codec, str(temporary)],
                capture_output=True,
                timeout=180,
                check=False,
            )
            if completed.returncode != 0 or temporary.stat().st_size == 0:
                continue
            text = _read_text(temporary)
            if text.strip():
                return text
        except (OSError, subprocess.TimeoutExpired):
            return None
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
    return None


def _is_matroska(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            return handle.read(4) == b"\x1a\x45\xdf\xa3"
    except OSError:
        return False


def _choose_track(tracks: list[_Track], prefer_lang: str | None, number: int | None):
    text = [track for track in tracks if track.codec in TEXT_CODECS and track.cues]
    if number is not None:
        chosen = next((track for track in text if track.number == number), None)
        if chosen is None:
            raise SubtitleLoadError(f"This file has no text subtitle track {number}.")
        return chosen
    if text:
        text.sort(key=lambda track: (_language_rank(track.language or track.name, prefer_lang), track.number))
        return text[0]
    if any(track.codec in IMAGE_CODECS for track in tracks):
        return "image"
    return None


def _read_matroska(path: Path) -> list[_Track]:
    scan = _Scan()
    with path.open("rb") as handle:
        end = handle.seek(0, 2)
        # Tracks are described before the clusters that carry them. Reading the
        # description first means a cluster can be skipped frame by frame instead
        # of held in memory — the frames are the video.
        handle.seek(0)
        _walk(handle, end, scan)
        scan.read_clusters = True
        handle.seek(0)
        _walk(handle, end, scan)
    return list(scan.tracks.values())


def _walk(handle, end: int, scan: _Scan) -> None:
    while handle.tell() < end:
        try:
            element_id, size = _read_element_header(handle)
        except EOFError:
            return
        data_at = handle.tell()
        child_end = end if size < 0 else data_at + size
        if child_end > end:
            return

        if element_id == _TRACKS and scan.read_clusters:
            # The first pass already stored the track list. Replacing those objects
            # now would throw away nothing yet, but it would also drop cues if a
            # cluster ever preceded the track list.
            _skip(handle, data_at, size, end)
            continue
        if element_id == _CLUSTER and not scan.read_clusters:
            _skip(handle, data_at, size, end)
            continue
        if element_id == _CLUSTER and scan.read_clusters:
            scan.cluster_ms = 0
            _walk(handle, child_end, scan)
            _skip(handle, child_end, 0, end)
            continue
        if element_id in (_SIMPLE_BLOCK, _BLOCK) and scan.read_clusters:
            _take_block(handle, size, scan, grouped=element_id == _BLOCK)
            continue
        if element_id in _CONTAINERS:
            if element_id == _TRACK_ENTRY:
                scan.drafting = _Track()
            _walk(handle, child_end, scan)
            if element_id == _TRACK_ENTRY and scan.drafting and scan.drafting.is_subtitle:
                if scan.drafting.codec in TEXT_CODECS or scan.drafting.codec in IMAGE_CODECS:
                    scan.tracks[scan.drafting.number] = scan.drafting
                scan.drafting = None
            if size < 0:
                return
            if handle.tell() < child_end:
                handle.seek(child_end)
            continue

        payload = b""
        if 0 <= size <= 1_000_000:
            payload = handle.read(size)
        else:
            _skip(handle, data_at, size, end)
        _apply(element_id, payload, scan)
        if size < 0:
            return


def _apply(element_id: int, payload: bytes, scan: _Scan) -> None:
    if element_id == _TIMECODE_SCALE and payload:
        scan.scale = _uint(payload) or _DEFAULT_SCALE
    elif element_id == _CLUSTER_TIMECODE:
        scan.cluster_ms = _to_ms(_uint(payload), scan.scale)
    elif scan.drafting is not None:
        track = scan.drafting
        if element_id == _TRACK_NUMBER:
            track.number = _uint(payload)
        elif element_id == _TRACK_TYPE:
            track.is_subtitle = _uint(payload) == _SUBTITLE_TRACK
        elif element_id == _CODEC_ID:
            track.codec = payload.decode("ascii", "replace")
        elif element_id == _CODEC_PRIVATE:
            track.private = payload
        elif element_id == _LANGUAGE:
            track.language = payload.decode("ascii", "replace")
        elif element_id == _NAME:
            track.name = payload.decode("utf-8", "replace")
        elif element_id == _COMP_ALGO:
            track.compressed = _uint(payload) == 0
        elif element_id == _COMP_SETTINGS:
            track.compression_header = payload
            track.compressed = True


def _take_block(handle, size: int, scan: _Scan, grouped: bool) -> None:
    start = handle.tell()
    if size < 4 or size > 500_000:
        _skip(handle, start, size, start + max(size, 0))
        return

    payload = handle.read(size)
    try:
        track_number, offset = _vint_at(payload, 0)
    except (ValueError, IndexError):
        return
    track = scan.tracks.get(track_number)
    if track is None or track.codec not in TEXT_CODECS or offset + 3 > len(payload):
        return

    relative = int.from_bytes(payload[offset : offset + 2], "big", signed=True)
    flags = payload[offset + 2]
    data = payload[offset + 3 :]
    if (flags >> 1) & 0x03:
        # Laced blocks are rare for text subtitles and awkward to split.
        return
    if track.compressed or track.compression_header:
        try:
            data = track.compression_header + zlib.decompress(data)
        except zlib.error:
            return

    text = data.decode("utf-8", "replace").strip("\x00").strip()
    if not text:
        return
    start_ms = scan.cluster_ms + _to_ms(relative, scan.scale)
    # A grouped block's duration is a sibling element. Simple blocks have none;
    # the cue runs until the next one.
    duration_ms = None
    if grouped:
        duration_ms = None
    track.cues.append((start_ms, duration_ms, text))


def _assemble(track: _Track) -> tuple[str, str]:
    if track.codec in {"S_TEXT/ASS", "S_TEXT/SSA"}:
        header = track.private.decode("utf-8", "replace").rstrip()
        lines = []
        for _start, _end, text in track.cues:
            lines.append(text if text.startswith("Dialogue") else f"Dialogue: {text}")
        body = "\n".join(lines)
        content = f"{header}\n{body}\n" if header else body + "\n"
        return content, "ass"

    cues = list(track.cues)
    rendered: list[str] = []
    for index, (start, end, text) in enumerate(cues):
        if end is None:
            end = cues[index + 1][0] if index + 1 < len(cues) else start + 3000
        if end <= start:
            end = start + 2000
        rendered.append(f"{index + 1}\n{_timestamp(start)} --> {_timestamp(end)}\n{text}\n")
    return "\n".join(rendered), "srt"


def _timestamp(ms: int) -> str:
    ms = max(0, int(ms))
    hours, ms = divmod(ms, 3_600_000)
    minutes, ms = divmod(ms, 60_000)
    seconds, millis = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def _to_ms(value: int, scale_ns: int) -> int:
    return int(value * scale_ns / 1_000_000)


def _uint(payload: bytes) -> int:
    return int.from_bytes(payload, "big") if payload else 0


def _skip(handle, data_at: int, size: int, end: int) -> None:
    if size < 0:
        handle.seek(end)
    else:
        handle.seek(data_at + size)


def _read_element_header(handle) -> tuple[int, int]:
    element_id, _ = _read_vint(handle, keep_marker=True)
    size, _ = _read_vint(handle, keep_marker=False)
    return element_id, size


def _read_vint(handle, keep_marker: bool) -> tuple[int, int]:
    first = handle.read(1)
    if not first:
        raise EOFError
    length = _vint_length(first[0])
    rest = handle.read(length - 1)
    if len(rest) != length - 1:
        raise EOFError
    return _vint_value(first + rest, keep_marker)


def _vint_at(payload: bytes, pos: int) -> tuple[int, int]:
    length = _vint_length(payload[pos])
    value, _ = _vint_value(payload[pos : pos + length], keep_marker=False)
    return value, pos + length


def _vint_length(first: int) -> int:
    if first == 0:
        raise ValueError("invalid ebml vint")
    mask = 0x80
    length = 1
    while first & mask == 0:
        mask >>= 1
        length += 1
        if length > 8:
            raise ValueError("invalid ebml vint")
    return length


def _vint_value(raw: bytes, keep_marker: bool) -> tuple[int, int]:
    length = len(raw)
    if keep_marker:
        return int.from_bytes(raw, "big"), length
    marker = 1 << (7 * length)
    value = int.from_bytes(raw, "big") & (marker - 1)
    # Every data bit set means "size unknown", which Matroska uses for a Segment
    # that runs to the end of the file.
    if value == marker - 1:
        return -1, length
    return value, length
