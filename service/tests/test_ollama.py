from __future__ import annotations

from pathlib import Path

import pytest

from subtrans import ollama


@pytest.mark.parametrize(
    "given, expected",
    [
        ("http://127.0.0.1:11434/v1", "http://127.0.0.1:11434"),
        ("http://127.0.0.1:11434/v1/", "http://127.0.0.1:11434"),
        ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
        ("http://box:1234/v1", "http://box:1234"),
        (None, ollama.DEFAULT_ROOT),
        ("", ollama.DEFAULT_ROOT),
    ],
)
def test_api_root_strips_the_openai_suffix(given, expected):
    assert ollama.api_root(given) == expected


def test_api_root_keeps_a_v1_that_is_part_of_the_host():
    assert ollama.api_root("http://v1.example.com") == "http://v1.example.com"


@pytest.mark.parametrize(
    "installed, wanted, expected",
    [
        (["qwen2.5:7b-instruct"], "qwen2.5:7b-instruct", True),
        (["llama3:latest"], "llama3", True),
        (["llama3:latest"], "llama3:latest", True),
        (["llama3:8b"], "llama3", False),
        (["llama3:latest"], "qwen2.5:7b", False),
        ([], "llama3", False),
        (["llama3:latest"], "", False),
    ],
)
def test_has_model_understands_the_implicit_latest_tag(installed, wanted, expected):
    assert ollama.has_model(installed, wanted) is expected


def test_chat_models_hides_embedding_models():
    models = ["qwen3.5:9b", "qwen3-embedding:0.6b", "nomic-embed-text:latest", "glm-4.7-flash"]
    assert ollama.chat_models(models) == ["qwen3.5:9b", "glm-4.7-flash"]


def test_status_reports_missing_install(monkeypatch):
    monkeypatch.setattr(ollama, "find_executable", lambda: None)
    monkeypatch.setattr(ollama, "installed_models", lambda *_: None)

    state = ollama.status(None, "llama3")

    assert not state.installed and not state.running and not state.ready
    assert ollama.DOWNLOAD_PAGE in state.detail


def test_status_reports_installed_but_stopped(monkeypatch):
    monkeypatch.setattr(ollama, "find_executable", lambda: Path("ollama.exe"))
    monkeypatch.setattr(ollama, "installed_models", lambda *_: None)

    state = ollama.status(None, "llama3")

    assert state.installed and not state.running and not state.ready
    assert "not running" in state.detail


def test_status_is_ready_when_the_model_is_present(monkeypatch):
    monkeypatch.setattr(ollama, "find_executable", lambda: Path("ollama.exe"))
    monkeypatch.setattr(ollama, "installed_models", lambda *_: ["llama3:latest"])

    state = ollama.status(None, "llama3")

    assert state.ready and state.model_present
    assert state.models == ["llama3:latest"]


def test_status_suggests_models_the_user_already_has(monkeypatch):
    monkeypatch.setattr(ollama, "find_executable", lambda: Path("ollama.exe"))
    monkeypatch.setattr(
        ollama, "installed_models", lambda *_: ["qwen3.5:9b", "qwen3-embedding:0.6b"]
    )

    state = ollama.status(None, "qwen2.5:7b-instruct")

    assert state.running and not state.model_present
    assert "qwen3.5:9b" in state.detail
    assert "qwen3-embedding:0.6b" not in state.detail
    assert state.models == ["qwen3.5:9b"]


def test_start_server_does_nothing_without_an_executable(monkeypatch):
    monkeypatch.setattr(ollama, "is_running", lambda *_, **__: False)
    monkeypatch.setattr(ollama, "find_executable", lambda: None)

    assert ollama.start_server(None) is False


def test_start_server_skips_launching_when_already_up(monkeypatch):
    monkeypatch.setattr(ollama, "is_running", lambda *_, **__: True)

    def explode() -> None:
        raise AssertionError("should not look for the executable when the server answers")

    monkeypatch.setattr(ollama, "find_executable", explode)

    assert ollama.start_server(None) is True
