"""Shipping a build that is already configured.

A packaged copy carries a starting config.toml so whoever receives it does not
have to pick an engine themselves. It must apply exactly once and never tread
on settings the person later changes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from subtrans import config as config_module
from subtrans.config import SEED_CONFIG_NAME, load_config, seed_config

SEED = """
[translation]
engine = "ollama"
target_lang = "sk"

[engines.ollama]
model = "qwen2.5:7b-instruct"
"""


@pytest.fixture
def packaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A pretend install: a bundle holding a seed, and an empty settings folder."""
    bundle = tmp_path / "bundle"
    data = tmp_path / "data"
    bundle.mkdir()
    data.mkdir()

    (bundle / SEED_CONFIG_NAME).write_text(SEED, encoding="utf-8")

    monkeypatch.setattr(config_module, "bundle_dir", lambda: bundle)
    monkeypatch.setattr(config_module, "DATA_DIR", data)
    return bundle, data


def test_a_packaged_build_starts_on_the_engine_it_shipped_with(packaged) -> None:
    _, data = packaged

    written = seed_config()

    assert written == data / "config.toml"
    assert load_config(written).engine == "ollama"


def test_settings_the_user_changed_are_never_overwritten(packaged) -> None:
    _, data = packaged
    existing = data / "config.toml"
    existing.write_text('[translation]\nengine = "google"\n', encoding="utf-8")

    assert seed_config() is None
    assert load_config(existing).engine == "google"


def test_running_from_source_seeds_nothing(tmp_path: Path, monkeypatch) -> None:
    bundle = tmp_path / "bundle"
    data = tmp_path / "data"
    bundle.mkdir()
    data.mkdir()

    monkeypatch.setattr(config_module, "bundle_dir", lambda: bundle)
    monkeypatch.setattr(config_module, "DATA_DIR", data)

    assert seed_config() is None
    assert not (data / "config.toml").exists()


def test_an_explicit_config_path_wins_over_the_seed(packaged, monkeypatch) -> None:
    _, data = packaged
    monkeypatch.setenv("SUBTRANS_CONFIG", str(data / "elsewhere.toml"))

    assert seed_config() is None
    assert not (data / "config.toml").exists()


def test_an_unwritable_settings_folder_does_not_crash_startup(packaged, monkeypatch) -> None:
    def refuse(*_args, **_kwargs):
        raise OSError("read-only")

    monkeypatch.setattr(config_module.shutil, "copyfile", refuse)

    assert seed_config() is None
