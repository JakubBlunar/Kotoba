from __future__ import annotations

import os
import shutil
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .paths import bundle_dir, data_dir

#: Settings and cache live here. Running from source this is the service folder;
#: as a packaged .exe it is a per-user folder that survives between runs.
DATA_DIR = data_dir()

_ENV_PREFIX = "SUBTRANS_"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_ENGINE = "google"
DEFAULT_TARGET_LANG = "sk"
DEFAULT_SOURCE_LANG = "en"
DEFAULT_DUAL_ORDER = "translated_first"


@dataclass
class Config:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    engine: str = DEFAULT_ENGINE
    target_lang: str = DEFAULT_TARGET_LANG
    source_lang: str | None = DEFAULT_SOURCE_LANG
    dual: bool = True
    dual_order: str = DEFAULT_DUAL_ORDER
    cache_enabled: bool = True
    cache_path: Path = field(default_factory=lambda: DATA_DIR / "cache.sqlite3")
    engines: dict[str, dict[str, Any]] = field(default_factory=dict)

    #: Where this config was loaded from, and where `save` will write it back.
    path: Path = field(default_factory=lambda: DATA_DIR / "config.toml")

    def engine_settings(self, name: str) -> dict[str, Any]:
        return dict(self.engines.get(name, {}))

    def is_ready(self) -> bool:
        """Whether the selected engine has everything it needs to run."""
        if self.engine in {"google", "openai"}:
            return bool(self.engines.get(self.engine, {}).get("api_key"))
        return True

    def save(self, path: Path | None = None) -> Path:
        target = Path(path or self.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_toml(self), encoding="utf-8")
        return target


#: Optional file inside the package, letting a build ship ready configured.
SEED_CONFIG_NAME = "first-run-config.toml"


def seed_config() -> Path | None:
    """Lay down the configuration a build was packaged with, once.

    This is what lets a copy handed to someone else start on the right engine
    instead of the generic default. It never overwrites an existing file, so it
    only ever affects a genuine first run.
    """
    if os.environ.get(f"{_ENV_PREFIX}CONFIG"):
        return None

    target = DATA_DIR / "config.toml"
    if target.exists():
        return None

    seed = bundle_dir() / SEED_CONFIG_NAME
    if not seed.is_file():
        return None

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(seed, target)
    except OSError:
        return None
    return target


def _as_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_config(path: str | os.PathLike[str] | None = None) -> Config:
    """Read config.toml (if present) and layer environment overrides on top."""
    if path is None:
        path = os.environ.get(f"{_ENV_PREFIX}CONFIG", DATA_DIR / "config.toml")
    path = Path(path)

    raw: dict[str, Any] = {}
    if path.is_file():
        with path.open("rb") as handle:
            raw = tomllib.load(handle)

    server = raw.get("server", {})
    translation = raw.get("translation", {})
    cache = raw.get("cache", {})

    # A missing key falls back to the default, but a key present and empty means
    # the user deliberately chose auto-detect, so the two cases differ.
    source_lang = translation.get("source_lang", DEFAULT_SOURCE_LANG)

    cfg = Config(
        path=path,
        host=server.get("host", DEFAULT_HOST),
        port=int(server.get("port", DEFAULT_PORT)),
        engine=translation.get("engine", DEFAULT_ENGINE),
        target_lang=translation.get("target_lang", DEFAULT_TARGET_LANG),
        source_lang=source_lang or None,
        dual=bool(translation.get("dual", True)),
        dual_order=translation.get("dual_order", DEFAULT_DUAL_ORDER),
        cache_enabled=bool(cache.get("enabled", True)),
        cache_path=Path(cache.get("path", "cache.sqlite3")),
        engines={k: dict(v) for k, v in raw.get("engines", {}).items()},
    )

    if not cfg.cache_path.is_absolute():
        cfg.cache_path = DATA_DIR / cfg.cache_path

    _apply_env(cfg)
    return cfg


def _apply_env(cfg: Config) -> None:
    env = os.environ

    if v := env.get(f"{_ENV_PREFIX}HOST"):
        cfg.host = v
    if v := env.get(f"{_ENV_PREFIX}PORT"):
        cfg.port = int(v)
    if v := env.get(f"{_ENV_PREFIX}ENGINE"):
        cfg.engine = v
    if v := env.get(f"{_ENV_PREFIX}TARGET_LANG"):
        cfg.target_lang = v
    if (v := env.get(f"{_ENV_PREFIX}SOURCE_LANG")) is not None:
        cfg.source_lang = v or None
    if v := env.get(f"{_ENV_PREFIX}DUAL"):
        cfg.dual = _as_bool(v)
    if v := env.get(f"{_ENV_PREFIX}CACHE_PATH"):
        cfg.cache_path = Path(v)

    # Per-engine credentials are the values most likely to come from the
    # environment rather than a file that could get committed by accident.
    for engine, key in (
        ("google", "GOOGLE_API_KEY"),
        ("openai", "OPENAI_API_KEY"),
    ):
        if v := env.get(f"{_ENV_PREFIX}{key}"):
            cfg.engines.setdefault(engine, {})["api_key"] = v

    for engine, key in (
        ("openai", "OPENAI_MODEL"),
        ("ollama", "OLLAMA_MODEL"),
    ):
        if v := env.get(f"{_ENV_PREFIX}{key}"):
            cfg.engines.setdefault(engine, {})["model"] = v

    for engine, key in (
        ("openai", "OPENAI_BASE_URL"),
        ("ollama", "OLLAMA_BASE_URL"),
    ):
        if v := env.get(f"{_ENV_PREFIX}{key}"):
            cfg.engines.setdefault(engine, {})["base_url"] = v


_ENGINE_COMMENTS = {
    "google": "# Cloud Translation v2. 500k characters a month are free.",
    "openai": "# Any OpenAI-compatible endpoint: OpenAI, Gemini, OpenRouter, LM Studio.",
    "ollama": "# A model running locally. No key, no cost.",
}


def _quote(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def render_toml(cfg: Config) -> str:
    """Serialise a Config, keeping the comments so a hand-editor still gets guidance.

    The setup page rewrites this file whenever a setting changes, so regenerating it
    from a template is more predictable than trying to patch the existing text.
    """
    lines = [
        "# Written by the Kotoba app -- safe to edit by hand.",
        "# Any value can also be overridden with an environment variable,",
        "# for example SUBTRANS_TARGET_LANG or SUBTRANS_GOOGLE_API_KEY.",
        "",
        "[server]",
        f"host = {_quote(cfg.host)}",
        f"port = {_quote(cfg.port)}",
        "",
        "[translation]",
        f"engine = {_quote(cfg.engine)}",
        "",
        "# ISO 639-1 code of the language to translate into.",
        f"target_lang = {_quote(cfg.target_lang)}",
        "",
        "# Leave empty to auto-detect.",
        f"source_lang = {_quote(cfg.source_lang or '')}",
        "",
        "# Keep the original line underneath the translation.",
        f"dual = {_quote(cfg.dual)}",
        '# "translated_first" or "original_first"',
        f"dual_order = {_quote(cfg.dual_order)}",
        "",
        "[cache]",
        f"enabled = {_quote(cfg.cache_enabled)}",
        f"path = {_quote(cfg.cache_path.name if cfg.cache_path.parent == DATA_DIR else cfg.cache_path)}",
    ]

    for name in sorted(cfg.engines):
        settings = cfg.engines[name]
        if not settings:
            continue
        lines.extend(["", f"[engines.{name}]"])
        if comment := _ENGINE_COMMENTS.get(name):
            lines.append(comment)
        for key in sorted(settings):
            lines.append(f"{key} = {_quote(settings[key])}")

    return "\n".join(lines) + "\n"
