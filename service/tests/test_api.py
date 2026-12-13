from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from subtrans.app import create_app
from subtrans.config import Config

VTT = """WEBVTT

00:00:01.000 --> 00:00:03.500
Where are you going?

00:00:04.000 --> 00:00:06.000
Nowhere in particular.
"""


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(
        engine="pseudo",
        target_lang="cs",
        source_lang="en",
        dual=True,
        cache_path=tmp_path / "cache.sqlite3",
        engines={"pseudo": {}},
    )


@pytest.fixture
async def client(config: Config):
    app = create_app(config)
    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http


class TestHealth:
    async def test_reports_engine_and_language(self, client: httpx.AsyncClient) -> None:
        body = (await client.get("/health")).json()

        assert body["status"] == "ok"
        assert body["engine"] == "pseudo"
        assert body["target_lang"] == "cs"
        assert "google" in body["engines"]
        assert "ollama" in body["engines"]


class TestTranslateSubtitle:
    async def test_translates_a_vtt_file(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/subtitle",
            json={"content": VTT, "url": "https://example.test/ep1.vtt"},
        )
        body = response.json()

        assert response.status_code == 200
        assert body["format"] == "vtt"
        assert body["line_count"] == 2
        assert body["translated_count"] == 2
        assert body["failed_count"] == 0
        assert body["content"].startswith("WEBVTT")
        assert "[cs] Where are you going?" in body["content"]
        assert body["content"].count("-->") == 2

    async def test_dual_mode_keeps_the_original(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/subtitle",
            json={"content": VTT, "dual": True},
        )
        content = response.json()["content"]

        assert "[cs] Where are you going?\nWhere are you going?" in content

    async def test_dual_can_be_disabled_per_request(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/subtitle",
            json={"content": VTT, "dual": False},
        )
        content = response.json()["content"]

        assert "[cs] Where are you going?" in content
        assert "\nWhere are you going?" not in content

    async def test_second_request_is_served_from_cache(self, client: httpx.AsyncClient) -> None:
        await client.post("/translate/subtitle", json={"content": VTT})
        body = (await client.post("/translate/subtitle", json={"content": VTT})).json()

        assert body["cached_count"] == 2
        assert body["translated_count"] == 0

    async def test_refresh_retranslates_instead_of_using_the_cache(
        self, client: httpx.AsyncClient
    ) -> None:
        await client.post("/translate/subtitle", json={"content": VTT})
        body = (
            await client.post("/translate/subtitle", json={"content": VTT, "refresh": True})
        ).json()

        assert body["cached_count"] == 0
        assert body["translated_count"] == 2

    async def test_unrecognised_payload_is_rejected(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/subtitle",
            json={"content": "<html><body>not subtitles</body></html>"},
        )
        assert response.status_code == 415

    async def test_unknown_engine_is_rejected(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/subtitle",
            json={"content": VTT, "engine": "nonexistent"},
        )
        assert response.status_code == 400
        assert "unknown engine" in response.json()["detail"]

    async def test_subtitle_with_no_cues_round_trips(self, client: httpx.AsyncClient) -> None:
        response = await client.post("/translate/subtitle", json={"content": "WEBVTT\n\n"})
        body = response.json()

        assert body["line_count"] == 0
        assert body["content"] == "WEBVTT\n\n"


class TestTranslateLines:
    async def test_translates_loose_lines(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/lines",
            json={"texts": ["Hello", "Goodbye"]},
        )
        body = response.json()

        assert body["texts"] == ["[cs] Hello", "[cs] Goodbye"]
        assert body["translated_count"] == 2

    async def test_target_language_can_be_overridden(self, client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/translate/lines",
            json={"texts": ["Hello"], "target_lang": "de"},
        )
        assert response.json()["texts"] == ["[de] Hello"]


class TestLocalFile:
    async def test_a_track_inside_the_file_is_translated_for_vlc(
        self, client: httpx.AsyncClient, tmp_path: Path
    ) -> None:
        from tests.test_media import _block, _mkv, _track

        video = tmp_path / "episode.mkv"
        video.write_bytes(
            _mkv(_track(1, 0x11, "S_TEXT/UTF8", "eng"), [_block(1, 1000, b"Where are you going?")])
        )

        response = await client.get("/translate/local", params={"path": str(video)})
        body = response.text

        assert response.status_code == 200
        assert "ok: yes" in body
        subtitle = next(
            line.split(": ", 1)[1] for line in body.splitlines() if line.startswith("subtitle:")
        )
        translated = Path(subtitle).read_text(encoding="utf-8")
        assert "[cs] Where are you going?" in translated


class TestClearCache:
    async def test_clear_reports_what_it_removed_and_empties_the_store(
        self, client: httpx.AsyncClient
    ) -> None:
        await client.post("/translate/subtitle", json={"content": VTT})
        assert (await client.get("/health")).json()["cache"]["entries"] == 2

        body = (await client.post("/cache/clear")).json()

        assert body["cleared"] == 2
        assert body["cache"]["entries"] == 0
        assert (await client.get("/health")).json()["cache"]["entries"] == 0

    async def test_clearing_an_empty_cache_is_fine(self, client: httpx.AsyncClient) -> None:
        body = (await client.post("/cache/clear")).json()
        assert body["cleared"] == 0
