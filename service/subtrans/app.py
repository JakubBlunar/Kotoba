from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import __version__
from .cache import TranslationCache
from .config import Config, load_config
from .engines import TranslationError, available_engines, build_engine
from .formats import UnknownFormatError, detect, get_format
from .translator import Translator

logger = logging.getLogger("subtrans")

#: Engine fields the desktop app is allowed to edit.
CONFIGURABLE_KEYS = ("api_key", "model", "base_url")


class SubtitleRequest(BaseModel):
    content: str
    url: str = ""
    content_type: str = ""
    format: str | None = None
    engine: str | None = None
    target_lang: str | None = None
    source_lang: str | None = None
    dual: bool | None = None
    dual_order: str | None = None
    #: A retry: translate afresh and overwrite the cached lines rather than reuse them.
    refresh: bool = False


class SubtitleResponse(BaseModel):
    content: str
    format: str
    engine: str
    line_count: int
    translated_count: int
    cached_count: int
    failed_count: int
    errors: list[str] = Field(default_factory=list)


class LinesRequest(BaseModel):
    texts: list[str]
    engine: str | None = None
    target_lang: str | None = None
    source_lang: str | None = None
    refresh: bool = False


class LinesResponse(BaseModel):
    texts: list[str]
    engine: str
    translated_count: int
    cached_count: int
    failed_count: int
    errors: list[str] = Field(default_factory=list)


class SettingsPayload(BaseModel):
    """Every field is optional; only what is sent gets changed."""

    engine: str | None = None
    target_lang: str | None = None
    source_lang: str | None = None
    dual: bool | None = None
    dual_order: str | None = None

    #: Applied to whichever engine the request selects.
    api_key: str | None = None
    model: str | None = None
    base_url: str | None = None


def _describe_engine(settings: dict[str, Any]) -> dict[str, Any]:
    """Report an engine's configuration without ever echoing the secret back."""
    return {
        "api_key_set": bool(settings.get("api_key")),
        "model": settings.get("model", ""),
        "base_url": settings.get("base_url", ""),
    }


def create_app(config: Config | None = None) -> FastAPI:
    config = config or load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.config = config
        app.state.cache = TranslationCache(config.cache_path, config.cache_enabled)
        app.state.cache.open()
        app.state.client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0))
        try:
            yield
        finally:
            await app.state.client.aclose()
            app.state.cache.close()

    app = FastAPI(title="Kotoba", version=__version__, lifespan=lifespan)

    # The service binds to loopback only, and the caller is a browser extension
    # whose origin is not knowable ahead of time.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def make_translator(engine_name: str) -> Translator:
        settings = config.engine_settings(engine_name)
        try:
            engine = build_engine(engine_name, settings, app.state.client)
        except TranslationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Translator(
            engine=engine,
            cache=app.state.cache,
            context_lines=int(settings.get("context_lines", 4)),
        )

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "engine": config.engine,
            "engines": available_engines(),
            "target_lang": config.target_lang,
            "source_lang": config.source_lang,
            "dual": config.dual,
            "dual_order": config.dual_order,
            "ready": config.is_ready(),
            "cache": await app.state.cache.stats(),
        }

    @app.get("/settings")
    async def read_settings() -> dict[str, Any]:
        return {
            "engine": config.engine,
            "engines": available_engines(),
            "target_lang": config.target_lang,
            "source_lang": config.source_lang or "",
            "dual": config.dual,
            "dual_order": config.dual_order,
            "ready": config.is_ready(),
            "config_path": str(config.path),
            "cache": await app.state.cache.stats(),
            "engine_config": {
                name: _describe_engine(config.engines.get(name, {}))
                for name in available_engines()
            },
        }

    @app.post("/settings")
    async def write_settings(payload: SettingsPayload) -> dict[str, Any]:
        if payload.engine is not None:
            if payload.engine not in available_engines():
                raise HTTPException(status_code=400, detail=f"unknown engine {payload.engine!r}")
            config.engine = payload.engine

        if payload.target_lang is not None:
            if not payload.target_lang.strip():
                raise HTTPException(status_code=400, detail="target language cannot be empty")
            config.target_lang = payload.target_lang.strip().lower()

        if payload.source_lang is not None:
            config.source_lang = payload.source_lang.strip().lower() or None

        if payload.dual is not None:
            config.dual = payload.dual

        if payload.dual_order is not None:
            config.dual_order = payload.dual_order

        settings = config.engines.setdefault(config.engine, {})
        for key in CONFIGURABLE_KEYS:
            value = getattr(payload, key)
            # An empty API key means "leave the stored one alone" rather than
            # "erase it", so the page never has to send the secret back.
            if value:
                settings[key] = value.strip()

        try:
            config.save()
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"could not save settings: {exc}") from exc

        logger.info("settings saved to %s", config.path)
        return await read_settings()

    @app.post("/translate/subtitle", response_model=SubtitleResponse)
    async def translate_subtitle(request: SubtitleRequest) -> SubtitleResponse:
        try:
            fmt = (
                get_format(request.format)
                if request.format
                else detect(request.content, request.url, request.content_type)
            )
        except UnknownFormatError as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc

        try:
            extraction = fmt.extract(request.content)
        except Exception as exc:
            logger.exception("failed to parse %s payload from %s", fmt.name, request.url)
            raise HTTPException(
                status_code=422, detail=f"could not parse {fmt.name}: {exc}"
            ) from exc

        engine_name = request.engine or config.engine
        translator = make_translator(engine_name)

        if not extraction.texts:
            return SubtitleResponse(
                content=request.content,
                format=fmt.name,
                engine=engine_name,
                line_count=0,
                translated_count=0,
                cached_count=0,
                failed_count=0,
            )

        result = await translator.translate(
            extraction.texts,
            request.target_lang or config.target_lang,
            request.source_lang if request.source_lang is not None else config.source_lang,
            refresh=request.refresh,
        )

        dual = config.dual if request.dual is None else request.dual
        rebuilt = fmt.rebuild(
            extraction,
            result.texts,
            dual,
            request.dual_order or config.dual_order,
        )

        logger.info(
            "%s from %s: %d lines (%d cached, %d translated, %d failed) via %s",
            fmt.name,
            request.url or "unknown",
            len(extraction.texts),
            result.cached_count,
            result.translated_count,
            result.failed_count,
            engine_name,
        )

        return SubtitleResponse(
            content=rebuilt,
            format=fmt.name,
            engine=engine_name,
            line_count=len(extraction.texts),
            translated_count=result.translated_count,
            cached_count=result.cached_count,
            failed_count=result.failed_count,
            errors=result.errors,
        )

    @app.post("/translate/lines", response_model=LinesResponse)
    async def translate_lines(request: LinesRequest) -> LinesResponse:
        engine_name = request.engine or config.engine
        translator = make_translator(engine_name)

        result = await translator.translate(
            request.texts,
            request.target_lang or config.target_lang,
            request.source_lang if request.source_lang is not None else config.source_lang,
            refresh=request.refresh,
        )
        return LinesResponse(
            texts=result.texts,
            engine=engine_name,
            translated_count=result.translated_count,
            cached_count=result.cached_count,
            failed_count=result.failed_count,
            errors=result.errors,
        )

    @app.post("/cache/clear")
    async def clear_cache() -> dict[str, Any]:
        cleared = await app.state.cache.clear()
        logger.info("translation memory cleared: %d entries removed", cleared)
        return {"cleared": cleared, "cache": await app.state.cache.stats()}

    return app
