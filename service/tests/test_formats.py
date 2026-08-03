from __future__ import annotations

import json

import pytest

from subtrans.formats import detect, get_format
from subtrans.formats.json3 import Json3Format
from subtrans.formats.substation import SubStationFormat
from subtrans.formats.webvtt import WebVTTFormat

VTT = """WEBVTT

NOTE this header should survive untouched

1
00:00:01.000 --> 00:00:03.500 line:90%
<i>Where are you going?</i>

2
00:00:04.000 --> 00:00:06.000
<v Speaker>Nowhere in particular.
Just out.
"""

SRT = """1
00:00:01,000 --> 00:00:03,500
Where are you going?

2
00:00:04,000 --> 00:00:06,000
Nowhere in particular.
"""

ASS = r"""[Script Info]
Title: Example
ScriptType: v4.00+

[V4+ Styles]
Format: Name, Fontname, Fontsize
Style: Default,Arial,48

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:01.00,0:00:03.50,Default,,0,0,0,,{\an8}Where are you going?
Dialogue: 0,0:00:04.00,0:00:06.00,Default,,0,0,0,,Nowhere{\i1} in particular{\i0}.\NJust out.
Comment: 0,0:00:07.00,0:00:08.00,Default,,0,0,0,,not rendered
Dialogue: 0,0:00:09.00,0:00:10.00,Default,,0,0,0,,{\p1}m 0 0 l 100 0 100 100{\p0}
"""


def _uppercase(texts: list[str]) -> list[str]:
    return [text.upper() for text in texts]


class TestDetection:
    @pytest.mark.parametrize(
        ("content", "expected"),
        [(VTT, "vtt"), (SRT, "srt"), (ASS, "ass")],
    )
    def test_detects_by_content(self, content: str, expected: str) -> None:
        assert detect(content).name == expected

    def test_detects_json3_by_url(self) -> None:
        payload = json.dumps({"events": [{"tStartMs": 0, "segs": [{"utf8": "Hi"}]}]})
        assert detect(payload, url="https://youtube.com/api/timedtext?v=x").name == "json3"

    def test_srt_sniff_does_not_claim_vtt(self) -> None:
        assert get_format("srt").sniff(VTT, "", "") is False


class TestWebVTT:
    def test_extracts_plain_text_without_markup(self) -> None:
        extraction = WebVTTFormat().extract(VTT)
        assert extraction.texts == [
            "Where are you going?",
            "Nowhere in particular.\nJust out.",
        ]

    def test_rebuild_preserves_header_timings_and_markup(self) -> None:
        fmt = WebVTTFormat()
        extraction = fmt.extract(VTT)
        out = fmt.rebuild(extraction, _uppercase(extraction.texts), dual=False, dual_order="")

        assert out.startswith("WEBVTT")
        assert "NOTE this header should survive untouched" in out
        assert "00:00:01.000 --> 00:00:03.500 line:90%" in out
        assert "<i>WHERE ARE YOU GOING?</i>" in out
        assert "<v Speaker>NOWHERE IN PARTICULAR.\nJUST OUT." in out

    def test_dual_keeps_original_underneath(self) -> None:
        fmt = WebVTTFormat()
        extraction = fmt.extract(VTT)
        out = fmt.rebuild(extraction, _uppercase(extraction.texts), True, "translated_first")

        assert "<i>WHERE ARE YOU GOING?</i>\n<i>Where are you going?</i>" in out

    def test_dual_order_can_be_flipped(self) -> None:
        fmt = WebVTTFormat()
        extraction = fmt.extract(VTT)
        out = fmt.rebuild(extraction, _uppercase(extraction.texts), True, "original_first")

        assert "<i>Where are you going?</i>\n<i>WHERE ARE YOU GOING?</i>" in out

    def test_cue_count_is_unchanged(self) -> None:
        fmt = WebVTTFormat()
        extraction = fmt.extract(VTT)
        out = fmt.rebuild(extraction, _uppercase(extraction.texts), True, "translated_first")

        assert out.count("-->") == VTT.count("-->")


class TestSubRip:
    def test_roundtrip(self) -> None:
        fmt = get_format("srt")
        extraction = fmt.extract(SRT)
        assert extraction.texts == ["Where are you going?", "Nowhere in particular."]

        out = fmt.rebuild(extraction, _uppercase(extraction.texts), dual=False, dual_order="")
        assert "00:00:01,000 --> 00:00:03,500\nWHERE ARE YOU GOING?" in out


class TestSubStation:
    def test_skips_comments_drawings_and_strips_tags(self) -> None:
        extraction = SubStationFormat().extract(ASS)
        assert extraction.texts == [
            "Where are you going?",
            "Nowhere in particular.\nJust out.",
        ]

    def test_rebuild_keeps_positioning_tag_and_hard_breaks(self) -> None:
        fmt = SubStationFormat()
        extraction = fmt.extract(ASS)
        out = fmt.rebuild(extraction, _uppercase(extraction.texts), dual=False, dual_order="")

        assert r"{\an8}WHERE ARE YOU GOING?" in out
        assert r"NOWHERE IN PARTICULAR.\NJUST OUT." in out
        assert "Comment: 0,0:00:07.00" in out
        assert r"{\p1}m 0 0 l 100 0 100 100{\p0}" in out
        assert out.count("Dialogue:") == ASS.count("Dialogue:")

    def test_dual_uses_ass_hard_break(self) -> None:
        fmt = SubStationFormat()
        extraction = fmt.extract(ASS)
        out = fmt.rebuild(extraction, _uppercase(extraction.texts), True, "translated_first")

        assert r"{\an8}WHERE ARE YOU GOING?\NWhere are you going?" in out
        # A dialogue line must never gain a real newline, only the \N escape.
        assert len(out.splitlines()) == len(ASS.splitlines())


class TestJson3:
    def test_roundtrip_preserves_timing(self) -> None:
        payload = json.dumps(
            {
                "events": [
                    {"tStartMs": 0, "dDurationMs": 900, "segs": [{"utf8": "Hello "}, {"utf8": "there"}]},
                    {"tStartMs": 900, "dDurationMs": 100, "segs": [{"utf8": "\n"}]},
                    {"tStartMs": 1000, "dDurationMs": 900, "segs": [{"utf8": "Goodbye"}]},
                ]
            }
        )
        fmt = Json3Format()
        extraction = fmt.extract(payload)
        assert extraction.texts == ["Hello there", "Goodbye"]

        out = json.loads(fmt.rebuild(extraction, _uppercase(extraction.texts), False, ""))
        assert out["events"][0]["segs"] == [{"utf8": "HELLO THERE"}]
        assert out["events"][0]["tStartMs"] == 0
        assert out["events"][1]["segs"] == [{"utf8": "\n"}]
        assert out["events"][2]["segs"] == [{"utf8": "GOODBYE"}]


class TestEdgeCases:
    def test_empty_cue_list_rebuilds_identically(self) -> None:
        content = "WEBVTT\n\n"
        fmt = WebVTTFormat()
        extraction = fmt.extract(content)
        assert extraction.texts == []
        assert fmt.rebuild(extraction, [], dual=True, dual_order="translated_first") == content

    def test_crlf_line_endings_survive(self) -> None:
        fmt = WebVTTFormat()
        content = VTT.replace("\n", "\r\n")
        extraction = fmt.extract(content)
        out = fmt.rebuild(extraction, extraction.texts, dual=False, dual_order="")
        assert out == content

    def test_identical_translation_does_not_duplicate_in_dual_mode(self) -> None:
        fmt = WebVTTFormat()
        extraction = fmt.extract(VTT)
        out = fmt.rebuild(extraction, extraction.texts, dual=True, dual_order="translated_first")
        assert out == VTT
