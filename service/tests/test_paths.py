from __future__ import annotations

import sys
from pathlib import Path

import pytest

from subtrans import paths


class TestRunningFromSource:
    def test_is_not_frozen(self) -> None:
        assert paths.is_frozen() is False

    def test_data_lives_beside_the_code(self) -> None:
        assert paths.data_dir() == Path(paths.__file__).resolve().parent.parent

    def test_extension_folder_is_the_repository_one(self) -> None:
        assert paths.extension_dir().name == "extension"

    def test_the_vlc_extension_is_copied_where_vlc_looks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(paths, "vlc_extensions_dir", lambda: tmp_path / "extensions")

        destination = paths.install_vlc_extension()

        assert destination == tmp_path / "extensions" / "kotoba.lua"
        assert "Translate subtitles" in destination.read_text(encoding="utf-8")


class TestFrozen:
    """A one-file build unpacks to a temporary folder that is deleted on exit, so
    anything that must survive a restart has to be written somewhere else."""

    @pytest.fixture
    def frozen(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        bundle = tmp_path / "_MEI12345"
        bundle.mkdir()
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData"))
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
        return bundle

    def test_bundle_points_at_the_unpack_folder(self, frozen: Path) -> None:
        assert paths.bundle_dir() == frozen

    def test_data_is_kept_outside_the_bundle(self, frozen: Path) -> None:
        data = paths.data_dir()

        assert frozen not in data.parents
        assert data != frozen
        assert data.name == paths.APP_FOLDER_NAME
        assert data.is_dir()

    def test_extension_is_copied_out_to_a_stable_folder(self, frozen: Path) -> None:
        source = frozen / "extension"
        (source / "src").mkdir(parents=True)
        (source / "manifest.json").write_text("{}", encoding="utf-8")
        (source / "src" / "page-hook.js").write_text("// hook", encoding="utf-8")

        target = paths.extension_dir()

        assert target.parent == paths.data_dir()
        assert (target / "manifest.json").read_text(encoding="utf-8") == "{}"
        assert (target / "src" / "page-hook.js").is_file()

    def test_copying_again_refreshes_the_files(self, frozen: Path) -> None:
        source = frozen / "extension"
        source.mkdir()
        (source / "manifest.json").write_text("old", encoding="utf-8")
        paths.extension_dir()

        (source / "manifest.json").write_text("new", encoding="utf-8")
        target = paths.extension_dir()

        assert (target / "manifest.json").read_text(encoding="utf-8") == "new"

    def test_a_missing_bundled_extension_is_not_fatal(self, frozen: Path) -> None:
        assert paths.extension_dir().name == "extension"

    def test_log_sits_in_the_data_folder(self, frozen: Path) -> None:
        assert paths.log_path().parent == paths.data_dir()


class TestAdoptingTheOldFolder:
    """Renaming the app must not cost anyone their settings or, worse, the
    translation cache that took an evening of GPU time to fill."""

    def test_an_existing_install_is_carried_over(self, tmp_path: Path) -> None:
        legacy = tmp_path / "SubtitleTranslator"
        legacy.mkdir()
        (legacy / "config.toml").write_text("engine = 'ollama'", encoding="utf-8")
        (legacy / "cache.sqlite3").write_bytes(b"cache")

        folder = tmp_path / "Kotoba"
        paths.adopt_legacy_folder(legacy, folder)

        assert (folder / "config.toml").read_text(encoding="utf-8") == "engine = 'ollama'"
        assert (folder / "cache.sqlite3").read_bytes() == b"cache"
        assert not legacy.exists()

    def test_a_folder_that_is_already_there_is_left_alone(self, tmp_path: Path) -> None:
        legacy = tmp_path / "SubtitleTranslator"
        legacy.mkdir()
        (legacy / "config.toml").write_text("old", encoding="utf-8")

        folder = tmp_path / "Kotoba"
        folder.mkdir()
        (folder / "config.toml").write_text("current", encoding="utf-8")

        paths.adopt_legacy_folder(legacy, folder)

        assert (folder / "config.toml").read_text(encoding="utf-8") == "current"

    def test_a_fresh_install_has_nothing_to_carry(self, tmp_path: Path) -> None:
        folder = tmp_path / "Kotoba"
        paths.adopt_legacy_folder(tmp_path / "SubtitleTranslator", folder)

        assert not folder.exists()

    def test_a_locked_folder_does_not_stop_the_app(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        legacy = tmp_path / "SubtitleTranslator"
        legacy.mkdir()

        def refuse(*_args, **_kwargs):
            raise OSError("in use")

        monkeypatch.setattr(Path, "rename", refuse)
        paths.adopt_legacy_folder(legacy, tmp_path / "Kotoba")
