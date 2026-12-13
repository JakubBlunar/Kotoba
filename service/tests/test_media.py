"""Subtitle tracks stored inside a Matroska file, rather than beside it."""

from __future__ import annotations

import zlib
from pathlib import Path

import pytest

from subtrans.media import IMAGE_MESSAGE, SubtitleLoadError, load_subtitles


def _vint(value: int) -> bytes:
    for length in range(1, 9):
        if value < (1 << (7 * length)):
            return (value | (1 << (7 * length))).to_bytes(length, "big")
    raise ValueError(value)


def _element(element_id: int, data: bytes) -> bytes:
    width = max(1, (element_id.bit_length() + 7) // 8)
    return element_id.to_bytes(width, "big") + _vint(len(data)) + data


def _uint(element_id: int, value: int, width: int = 1) -> bytes:
    return _element(element_id, value.to_bytes(width, "big"))


def _text(element_id: int, value: str) -> bytes:
    return _element(element_id, value.encode())


def _block(track: int, relative_ms: int, payload: bytes) -> bytes:
    body = _vint(track) + relative_ms.to_bytes(2, "big", signed=True) + bytes([0x80]) + payload
    return _element(0xA3, body)


def _track(number: int, kind: int, codec: str, language: str, extra: bytes = b"") -> bytes:
    body = (
        _uint(0xD7, number)
        + _uint(0x83, kind)
        + _text(0x86, codec)
        + _text(0x22B59C, language)
        + extra
    )
    return _element(0xAE, body)


def _compression() -> bytes:
    return _element(0x6D80, _element(0x6240, _element(0x5034, _uint(0x4254, 0))))


def _mkv(tracks: bytes, blocks: list[bytes]) -> bytes:
    cluster = _element(0x1F43B675, _uint(0xE7, 0) + b"".join(blocks))
    segment = _element(0x18538067, _element(0x1654AE6B, tracks) + cluster)
    header = _element(0x1A45DFA3, _text(0x4282, "matroska"))
    return header + segment


def test_a_text_track_inside_the_file_becomes_subrip(tmp_path: Path) -> None:
    video = tmp_path / "episode.mkv"
    video.write_bytes(
        _mkv(
            _track(1, 0x01, "V_MPEG4/ISO/AVC", "und")
            + _track(2, 0x11, "S_TEXT/UTF8", "eng"),
            [_block(2, 1000, b"Hello there"), _block(2, 4000, b"Keep going")],
        )
    )

    loaded = load_subtitles(video, prefer_lang="en")

    assert loaded.origin == "embedded"
    assert "Hello there" in loaded.content
    assert "00:00:01,000 --> 00:00:04,000" in loaded.content
    assert "00:00:04,000 --> 00:00:07,000" in loaded.content


def test_the_english_track_wins_over_another_language(tmp_path: Path) -> None:
    video = tmp_path / "episode.mkv"
    video.write_bytes(
        _mkv(
            _track(1, 0x11, "S_TEXT/UTF8", "jpn") + _track(2, 0x11, "S_TEXT/UTF8", "eng"),
            [_block(1, 1000, "こんにちは".encode()), _block(2, 1000, b"Hello there")],
        )
    )

    loaded = load_subtitles(video, prefer_lang="en")

    assert "Hello there" in loaded.content
    assert "こんにちは" not in loaded.content


def test_a_compressed_track_is_inflated(tmp_path: Path) -> None:
    video = tmp_path / "episode.mkv"
    video.write_bytes(
        _mkv(
            _track(1, 0x11, "S_TEXT/UTF8", "eng", _compression()),
            [_block(1, 500, zlib.compress(b"Compressed line"))],
        )
    )

    loaded = load_subtitles(video, prefer_lang="en")

    assert "Compressed line" in loaded.content


def test_a_picture_track_is_reported_as_not_text(tmp_path: Path) -> None:
    video = tmp_path / "episode.mkv"
    video.write_bytes(_mkv(_track(1, 0x11, "S_HDMV/PGS", "eng"), []))

    with pytest.raises(SubtitleLoadError, match="picture"):
        load_subtitles(video, prefer_lang="en")


def test_an_srt_next_to_the_video_is_used_when_the_container_has_no_text_track(
    tmp_path: Path,
) -> None:
    video = tmp_path / "episode.mp4"
    video.write_bytes(b"not a real mp4")
    sidecar = tmp_path / "episode.en.srt"
    sidecar.write_text("1\n00:00:01,000 --> 00:00:02,000\nFrom the sidecar\n", encoding="utf-8")

    loaded = load_subtitles(video, prefer_lang="en")

    assert loaded.origin == "sidecar"
    assert "From the sidecar" in loaded.content


def test_the_picture_message_names_the_situation() -> None:
    assert "picture" in IMAGE_MESSAGE.lower()
