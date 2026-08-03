"""Finding, starting and provisioning a local Ollama server.

Ollama is a separate program. The app can start it and pull a model, but it cannot
install it, so every function here degrades to "not installed" rather than raising.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import httpx

DEFAULT_ROOT = "http://127.0.0.1:11434"
DOWNLOAD_PAGE = "https://ollama.com/download"

#: How long to wait for a freshly started server to answer.
START_TIMEOUT_S = 25.0

ProgressCallback = Callable[[str, int, int], None]


@dataclass
class OllamaStatus:
    installed: bool = False
    running: bool = False
    model_present: bool = False
    models: list[str] = field(default_factory=list)
    detail: str = ""

    @property
    def ready(self) -> bool:
        return self.running and self.model_present


def api_root(base_url: str | None) -> str:
    """Ollama's own API sits beside the OpenAI-compatible one, not under /v1."""
    root = (base_url or DEFAULT_ROOT).rstrip("/")
    if root.endswith("/v1"):
        root = root[: -len("/v1")]
    return root or DEFAULT_ROOT


def _candidate_paths() -> Iterable[Path]:
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            yield Path(local) / "Programs" / "Ollama" / "ollama.exe"
        for root in filter(None, (os.environ.get("ProgramFiles"),)):
            yield Path(root) / "Ollama" / "ollama.exe"
    elif sys.platform == "darwin":
        yield Path("/usr/local/bin/ollama")
        yield Path("/opt/homebrew/bin/ollama")
        yield Path("/Applications/Ollama.app/Contents/Resources/ollama")
    else:
        yield Path("/usr/local/bin/ollama")
        yield Path("/usr/bin/ollama")


def find_executable() -> Path | None:
    found = shutil.which("ollama")
    if found:
        return Path(found)
    for candidate in _candidate_paths():
        if candidate.is_file():
            return candidate
    return None


def installed_models(base_url: str | None = None, timeout: float = 3.0) -> list[str] | None:
    """Model names the server already has, or None when it is not answering."""
    try:
        response = httpx.get(f"{api_root(base_url)}/api/tags", timeout=timeout)
        response.raise_for_status()
    except Exception:
        return None

    try:
        entries = response.json().get("models", [])
    except ValueError:
        return []
    return [str(entry.get("name", "")) for entry in entries if entry.get("name")]


def chat_models(models: list[str]) -> list[str]:
    """Drop models that cannot hold a conversation, so the picker only offers usable ones."""
    return [name for name in models if "embed" not in name.lower()]


def has_model(models: list[str], wanted: str) -> bool:
    """Ollama reports "qwen2.5:7b-instruct" but accepts a bare name meaning ":latest"."""
    if not wanted:
        return False
    target = wanted if ":" in wanted else f"{wanted}:latest"
    return any(name == target or name == wanted for name in models)


def is_running(base_url: str | None = None, timeout: float = 2.0) -> bool:
    return installed_models(base_url, timeout) is not None


def start_server(base_url: str | None = None, timeout: float = START_TIMEOUT_S) -> bool:
    """Launch `ollama serve` in the background and wait for it to answer."""
    if is_running(base_url):
        return True

    executable = find_executable()
    if executable is None:
        return False

    flags = 0
    if sys.platform == "win32":
        # Detach so closing this app does not kill the server, and keep the
        # console window from flashing up.
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )

    try:
        subprocess.Popen(
            [str(executable), "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError:
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_running(base_url, timeout=1.0):
            return True
        time.sleep(0.5)
    return False


def status(base_url: str | None, model: str) -> OllamaStatus:
    executable = find_executable()
    models = installed_models(base_url)

    if models is None:
        return OllamaStatus(
            installed=executable is not None,
            detail=(
                "Ollama is installed but not running."
                if executable
                else f"Ollama is not installed. Get it from {DOWNLOAD_PAGE}"
            ),
        )

    present = has_model(models, model)
    usable = chat_models(models)

    if present:
        detail = f"Ready, using {model}."
    elif usable:
        detail = (
            f"{model} is not downloaded, but you already have "
            f"{', '.join(usable[:4])}{'…' if len(usable) > 4 else ''}. "
            "Pick one from Model, or press Download model to fetch this one."
        )
    else:
        detail = f"The model {model} has not been downloaded yet."

    return OllamaStatus(
        installed=True,
        running=True,
        model_present=present,
        models=usable,
        detail=detail,
    )


def pull_model(
    model: str,
    base_url: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> None:
    """Download a model, reporting progress. Raises on failure.

    Models run to several gigabytes, so there is no timeout on the read.
    """
    url = f"{api_root(base_url)}/api/pull"
    timeout = httpx.Timeout(None, connect=10.0)

    with httpx.stream("POST", url, json={"model": model, "stream": True}, timeout=timeout) as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if not line.strip():
                continue
            try:
                update = json.loads(line)
            except ValueError:
                continue

            if error := update.get("error"):
                raise RuntimeError(str(error))

            if on_progress:
                on_progress(
                    str(update.get("status", "")),
                    int(update.get("completed") or 0),
                    int(update.get("total") or 0),
                )


def warm_up(model: str, base_url: str | None = None, keep_alive: str = "30m") -> bool:
    """Ask Ollama to load the model now so the first episode is not slow.

    Ollama unloads an idle model, so this is a hint rather than a guarantee.
    """
    try:
        response = httpx.post(
            f"{api_root(base_url)}/api/generate",
            json={"model": model, "prompt": "", "stream": False, "keep_alive": keep_alive},
            timeout=httpx.Timeout(300.0, connect=5.0),
        )
        return response.status_code == 200
    except Exception:
        return False
