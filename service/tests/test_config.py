from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from subtrans.app import create_app
from subtrans.config import Config, load_config


@pytest.fixture
def config_path(tmp_path: Path) -> Path:
    return tmp_path / "config.toml"


class TestDefaults:
    def test_first_run_translates_english_to_slovak(self, config_path: Path) -> None:
        cfg = load_config(config_path)

        assert cfg.source_lang == "en"
        assert cfg.target_lang == "sk"
        assert cfg.dual is True

    def test_an_explicitly_empty_source_means_auto_detect(self, config_path: Path) -> None:
        config_path.write_text('[translation]\nsource_lang = ""\n', encoding="utf-8")

        assert load_config(config_path).source_lang is None

    def test_a_missing_source_falls_back_to_the_default(self, config_path: Path) -> None:
        config_path.write_text('[translation]\ntarget_lang = "pl"\n', encoding="utf-8")
        cfg = load_config(config_path)

        assert cfg.target_lang == "pl"
        assert cfg.source_lang == "en"


class TestRoundTrip:
    def test_saved_settings_reload_identically(self, config_path: Path) -> None:
        original = load_config(config_path)
        original.target_lang = "pl"
        original.source_lang = "ja"
        original.dual = False
        original.dual_order = "original_first"
        original.engine = "openai"
        original.engines["openai"] = {"api_key": "secret", "model": "gpt-4o-mini"}
        original.save()

        reloaded = load_config(config_path)

        assert reloaded.target_lang == "pl"
        assert reloaded.source_lang == "ja"
        assert reloaded.dual is False
        assert reloaded.dual_order == "original_first"
        assert reloaded.engine == "openai"
        assert reloaded.engines["openai"]["api_key"] == "secret"
        assert reloaded.engines["openai"]["model"] == "gpt-4o-mini"

    def test_auto_detect_survives_a_round_trip(self, config_path: Path) -> None:
        cfg = load_config(config_path)
        cfg.source_lang = None
        cfg.save()

        assert load_config(config_path).source_lang is None

    def test_saved_file_keeps_its_comments(self, config_path: Path) -> None:
        load_config(config_path).save()
        text = config_path.read_text(encoding="utf-8")

        assert "# ISO 639-1 code" in text
        assert "[translation]" in text


class TestReadiness:
    def test_google_needs_a_key(self, config_path: Path) -> None:
        cfg = load_config(config_path)
        cfg.engine = "google"

        assert cfg.is_ready() is False
        cfg.engines["google"] = {"api_key": "abc"}
        assert cfg.is_ready() is True

    def test_local_engines_are_always_ready(self, config_path: Path) -> None:
        cfg = load_config(config_path)
        cfg.engine = "ollama"

        assert cfg.is_ready() is True


@pytest.fixture
async def client(tmp_path: Path):
    config = Config(
        engine="pseudo",
        target_lang="sk",
        source_lang="en",
        cache_path=tmp_path / "cache.sqlite3",
        path=tmp_path / "config.toml",
        engines={"google": {"api_key": "existing-key"}},
    )
    app = create_app(config)
    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http, config


class TestSettingsEndpoint:
    async def test_never_echoes_the_api_key(self, client) -> None:
        http, _ = client
        body = (await http.get("/settings")).json()

        assert body["engine_config"]["google"]["api_key_set"] is True
        assert "existing-key" not in (await http.get("/settings")).text

    async def test_changes_are_applied_and_persisted(self, client) -> None:
        http, config = client
        await http.post("/settings", json={"target_lang": "PL", "dual": False})

        assert config.target_lang == "pl"
        assert config.dual is False
        assert load_config(config.path).target_lang == "pl"

    async def test_an_empty_key_does_not_erase_the_stored_one(self, client) -> None:
        http, config = client
        await http.post("/settings", json={"engine": "google", "api_key": ""})

        assert config.engines["google"]["api_key"] == "existing-key"

    async def test_a_new_key_replaces_the_old_one(self, client) -> None:
        http, config = client
        await http.post("/settings", json={"engine": "google", "api_key": "fresh"})

        assert config.engines["google"]["api_key"] == "fresh"

    async def test_source_language_can_be_cleared_to_auto_detect(self, client) -> None:
        http, config = client
        await http.post("/settings", json={"source_lang": ""})

        assert config.source_lang is None

    async def test_rejects_an_empty_target_language(self, client) -> None:
        http, _ = client
        response = await http.post("/settings", json={"target_lang": "  "})

        assert response.status_code == 400

    async def test_rejects_an_unknown_engine(self, client) -> None:
        http, _ = client
        response = await http.post("/settings", json={"engine": "nope"})

        assert response.status_code == 400

    async def test_changed_settings_take_effect_immediately(self, client) -> None:
        http, _ = client
        await http.post("/settings", json={"target_lang": "de"})
        body = (await http.post("/translate/lines", json={"texts": ["Hello"]})).json()

        assert body["texts"] == ["[de] Hello"]
