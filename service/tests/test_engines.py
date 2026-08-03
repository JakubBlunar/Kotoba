"""What the user is told when a translation backend misbehaves.

The messages matter more than usual here: they are shown to someone who has no
idea what a connection error is, so each one has to name the fix.
"""

from __future__ import annotations

import json

import httpx
import pytest

from subtrans.engines.base import TranslationError
from subtrans.engines.openai_compat import OllamaEngine, OpenAICompatibleEngine

LINES = ["I never thought I would see you again."]


def engine_for(handler, cls=OllamaEngine, settings=None):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return cls(settings or {"model": "qwen2.5:7b-instruct"}, client)


def raising(exception):
    def handler(request: httpx.Request) -> httpx.Response:
        raise exception(f"boom for {request.url}", request=request)

    return handler


def responding(status: int, body: str):
    return lambda request: httpx.Response(status, text=body)


async def test_a_stopped_ollama_says_so_and_names_the_button():
    engine = engine_for(raising(httpx.ConnectError))

    with pytest.raises(TranslationError) as error:
        await engine.translate_batch(LINES, "sk", "en")

    assert "Ollama is not running" in str(error.value)
    assert "Start Ollama" in str(error.value)


async def test_a_missing_model_points_at_the_download_button():
    body = json.dumps({"error": {"message": 'model "qwen2.5:7b-instruct" not found'}})
    engine = engine_for(responding(404, body))

    with pytest.raises(TranslationError) as error:
        await engine.translate_batch(LINES, "sk", "en")

    assert "has not been downloaded" in str(error.value)
    assert "Download model" in str(error.value)


async def test_a_slow_model_explains_itself_instead_of_raising_httpx():
    """A reasoning model can stall for minutes; that used to surface as a stack trace."""
    engine = engine_for(raising(httpx.ReadTimeout))

    with pytest.raises(TranslationError) as error:
        await engine.translate_batch(LINES, "sk", "en")

    message = str(error.value)
    assert "took too long" in message
    assert "Reasoning models" in message


async def test_other_http_failures_keep_the_server_wording():
    engine = engine_for(responding(500, "upstream exploded"))

    with pytest.raises(TranslationError) as error:
        await engine.translate_batch(LINES, "sk", "en")

    assert "HTTP 500" in str(error.value)


async def test_a_generic_endpoint_reports_its_own_address():
    settings = {"model": "gpt-4o-mini", "base_url": "https://example.test/v1", "api_key": "k"}
    engine = engine_for(raising(httpx.ConnectError), OpenAICompatibleEngine, settings)

    with pytest.raises(TranslationError) as error:
        await engine.translate_batch(LINES, "sk", "en")

    assert "https://example.test/v1" in str(error.value)
    assert "Ollama" not in str(error.value)


def answering(lines: list[str], captured: dict | None = None):
    """A backend that returns `lines`, optionally recording the request it got."""

    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.update(json.loads(request.content))
        body = {"choices": [{"message": {"content": json.dumps({"lines": lines})}}]}
        return httpx.Response(200, text=json.dumps(body))

    return handler


async def test_context_is_marked_as_reference_only():
    """Without this the model translates the context too and returns too many lines.

    That failure is deterministic at these temperatures, so it cost every
    affected line on every replay until the prompt spelled the rule out.
    """
    captured: dict = {}
    engine = engine_for(answering(["preložené"], captured))

    await engine.translate_batch(["one"], "sk", "en", ["before"], ["after"])

    system, user = (message["content"] for message in captured["messages"])
    payload = json.loads(user)

    assert payload["lines"] == ["one"]
    assert payload["preceding_context"] == ["before"]
    assert payload["following_context"] == ["after"]

    assert "exactly 1 strings" in system, "the count must cover the lines, not the context"
    assert "never translate them" in system
    assert "never let them appear in your answer" in system


async def test_the_asked_for_count_ignores_context_length():
    captured: dict = {}
    engine = engine_for(answering(["a", "b"], captured))

    await engine.translate_batch(["one", "two"], "sk", "en", ["x", "y", "z"], ["p", "q"])

    assert "exactly 2 strings" in captured["messages"][0]["content"]


async def test_padding_around_a_line_is_trimmed():
    engine = engine_for(answering(["  Nikdy som neveril.  "]))

    assert await engine.translate_batch(["x"], "sk", "en") == ["Nikdy som neveril."]


async def test_a_good_answer_still_comes_back_intact():
    payload = {
        "choices": [
            {"message": {"content": json.dumps({"lines": ["Nikdy som nečakal, že ťa uvidím."]})}}
        ]
    }
    engine = engine_for(responding(200, json.dumps(payload)))

    assert await engine.translate_batch(LINES, "sk", "en") == ["Nikdy som nečakal, že ťa uvidím."]
