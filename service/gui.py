"""Desktop front end. Runs the translation service in-process and edits its settings.

Leaving this window open is all that is required while watching something; closing it
stops the service. Tkinter ships with Python, so this adds no dependencies.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import ttk

import uvicorn

from subtrans import __version__, ollama, updates
from subtrans.app import create_app
from subtrans.config import Config, load_config, seed_config
from subtrans.engines import available_engines
from subtrans.paths import (
    extension_dir,
    icon_path,
    install_vlc_extension,
    is_frozen,
    log_path,
    logo_path,
)
from subtrans.theme import BAD, FIELD, GOOD, MUTED, TEXT, WARN, apply_theme
from tray import Tray

GOOGLE_CONSOLE = "https://console.cloud.google.com/apis/credentials"

LANGUAGES: list[tuple[str, str]] = [
    ("sk", "Slovak"), ("cs", "Czech"), ("pl", "Polish"), ("hu", "Hungarian"),
    ("en", "English"), ("de", "German"), ("fr", "French"), ("es", "Spanish"),
    ("it", "Italian"), ("pt", "Portuguese"), ("nl", "Dutch"), ("ro", "Romanian"),
    ("hr", "Croatian"), ("sr", "Serbian"), ("sl", "Slovenian"), ("bg", "Bulgarian"),
    ("uk", "Ukrainian"), ("ru", "Russian"), ("el", "Greek"), ("tr", "Turkish"),
    ("sv", "Swedish"), ("da", "Danish"), ("fi", "Finnish"), ("no", "Norwegian"),
    ("ja", "Japanese"), ("ko", "Korean"), ("zh", "Chinese"), ("vi", "Vietnamese"),
    ("th", "Thai"), ("id", "Indonesian"), ("ar", "Arabic"), ("hi", "Hindi"),
]

APP_NAME = "Kotoba"

SAMPLE_LINES = [
    "I never thought it would end like this.",
    "Don't worry about me. Just keep going.",
    "You have gotten stronger since we last met.",
]

NEEDS_KEY = {"google", "openai"}
NEEDS_ENDPOINT = {"openai", "ollama"}

DUAL_ORDERS = [("translated_first", "Translation on top"), ("original_first", "Original on top")]


class LogQueueHandler(logging.Handler):
    def __init__(self, sink: queue.Queue[str]) -> None:
        super().__init__()
        self.sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.sink.put_nowait(self.format(record))
        except queue.Full:
            pass


class ServiceThread:
    """Owns the uvicorn server running on a background thread."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.server: uvicorn.Server | None = None
        self.thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self.server and self.server.started and self.thread and self.thread.is_alive())

    @property
    def finished(self) -> bool:
        return bool(self.thread and not self.thread.is_alive())

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return

        settings = uvicorn.Config(
            create_app(self.config),
            host=self.config.host,
            port=self.config.port,
            log_level="warning",
        )
        self.server = uvicorn.Server(settings)
        # Signal handlers can only be installed on the main thread.
        self.server.install_signal_handlers = lambda: None
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        if self.server:
            self.server.should_exit = True
        if self.thread:
            self.thread.join(timeout=timeout)
        self.server = None
        self.thread = None


class App(ttk.Frame):
    def __init__(self, root: tk.Tk, config: Config) -> None:
        super().__init__(root, padding=16)
        self.root = root
        self.config_data = config
        self.service = ServiceThread(config)
        self.logs: queue.Queue[str] = queue.Queue(maxsize=500)
        self.results: queue.Queue[tuple[str, object]] = queue.Queue()
        self.saved_after: str | None = None
        self.ollama_busy = False
        self.ollama_ready = False
        self.cache_polled = False
        self.test_sources: list[str] = []
        self.tray: Tray | None = None
        self.mentioned_tray = False
        apply_theme(root)
        threading.Thread(target=self._update_worker, daemon=True).start()

        self.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self._build()
        self._attach_logging()
        self._load_into_widgets()

        self.service.start()
        self.after(400, self._poll)

        if config.engine == "ollama":
            self.refresh_ollama(autostart=True)

    # ------------------------------------------------------------------ layout

    def _build(self) -> None:
        row = 0

        header = ttk.Frame(self)
        header.grid(row=row, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        row += 1

        ttk.Label(header, text="Kotoba", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text=f"version {__version__}", style="Muted.TLabel").grid(
            row=0, column=1, sticky="e"
        )

        accent = tk.Frame(self, bg="#5b8cff", height=3, bd=0, highlightthickness=0)
        accent.grid(row=row, column=0, sticky="ew", pady=(8, 12))
        accent.grid_propagate(False)
        row += 1

        self.status = ttk.Label(self, text="Starting…", font=("Segoe UI", 12, "bold"))
        self.status.grid(row=row, column=0, sticky="w")
        row += 1

        self.detail = ttk.Label(self, text="", style="Muted.TLabel")
        self.detail.grid(row=row, column=0, sticky="w", pady=(2, 14))
        row += 1

        languages = self._section("Languages", row)
        row += 1

        self.source_var = tk.StringVar()
        self.target_var = tk.StringVar()
        self.dual_var = tk.BooleanVar()
        self.order_var = tk.StringVar()

        self._combo(languages, 0, "Subtitles are in", self.source_var,
                    ["Detect automatically"] + [name for _, name in LANGUAGES],
                    lambda: self._save(source_lang=self._source_code()))
        self._combo(languages, 1, "Translate them to", self.target_var,
                    [name for _, name in LANGUAGES],
                    lambda: self._save(target_lang=code_for(self.target_var.get())))

        ttk.Checkbutton(
            languages,
            text="Show the original line underneath the translation",
            style="Card.TCheckbutton",
            variable=self.dual_var,
            command=lambda: self._save(dual=self.dual_var.get()),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self._combo(languages, 3, "Order", self.order_var,
                    [label for _, label in DUAL_ORDERS],
                    lambda: self._save(dual_order=order_code(self.order_var.get())))

        translator = self._section("Translator", row)
        row += 1

        self.engine_var = tk.StringVar()
        self.key_var = tk.StringVar()
        self.model_var = tk.StringVar()
        self.base_url_var = tk.StringVar()

        self._combo(translator, 0, "Service", self.engine_var, available_engines(),
                    self._on_engine_change)

        self.key_label, self.key_entry = self._entry(
            translator, 1, "API key", self.key_var, self._on_key_change, secret=True
        )
        self.key_hint = ttk.Label(translator, text="", style="CardMuted.TLabel")
        self.key_hint.grid(row=2, column=1, sticky="w", pady=(0, 4))

        self.model_label, self.model_entry = self._entry(
            translator, 3, "Model", self.model_var, self._on_model_change, suggestions=True
        )
        self.base_url_label, self.base_url_entry = self._entry(
            translator, 4, "Address", self.base_url_var,
            lambda: self._save(base_url=self.base_url_var.get().strip())
        )

        self.key_help = ttk.Button(
            translator, text="How do I get a key?", command=self._show_key_help
        )
        self.key_help.grid(row=5, column=1, sticky="w", pady=(6, 0))

        self.ollama_frame = self._section("Local model", row)
        row += 1

        self.ollama_status = ttk.Label(
            self.ollama_frame, text="Checking…", style="Card.TLabel", wraplength=470, justify="left"
        )
        self.ollama_status.grid(row=0, column=0, columnspan=3, sticky="w")

        self.ollama_start = ttk.Button(
            self.ollama_frame, text="Start Ollama", command=self._start_ollama
        )
        self.ollama_start.grid(row=1, column=0, sticky="w", pady=(10, 0))

        self.ollama_download = ttk.Button(
            self.ollama_frame, text="Download model", style="Accent.TButton",
            command=self._download_model,
        )
        self.ollama_download.grid(row=1, column=1, sticky="w", padx=8, pady=(10, 0))

        self.ollama_get = ttk.Button(
            self.ollama_frame,
            text="Get Ollama",
            command=lambda: webbrowser.open(ollama.DOWNLOAD_PAGE),
        )
        self.ollama_get.grid(row=1, column=2, sticky="w", pady=(10, 0))

        self.ollama_progress = ttk.Progressbar(self.ollama_frame, mode="determinate", maximum=100)
        self.ollama_progress.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.ollama_progress.grid_remove()

        check = self._section("Check it works", row)
        row += 1

        ttk.Label(check, text="Test line", style="Card.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 12)
        )

        self.test_var = tk.StringVar(value=SAMPLE_LINES[0])
        test_entry = ttk.Entry(check, textvariable=self.test_var)
        test_entry.grid(row=0, column=1, sticky="ew")
        test_entry.bind("<Return>", lambda _event: self._run_test())

        self.test_button = ttk.Button(
            check, text="Translate", style="Accent.TButton", command=self._run_test
        )
        self.test_button.grid(row=0, column=2, sticky="w", padx=(10, 0))

        ttk.Label(check, text="Edit the line to compare how different models handle it.",
                  style="CardMuted.TLabel").grid(row=1, column=1, sticky="w", pady=(3, 0))

        self.sample = ttk.Label(check, text="", style="Card.TLabel", justify="left", wraplength=520)
        self.sample.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 0))

        self.saved_label = ttk.Label(check, text="", style="Card.TLabel", foreground=GOOD)
        self.saved_label.grid(row=3, column=0, columnspan=3, sticky="w")

        memory = self._section("Saved translations", row)
        row += 1

        self.cache_label = ttk.Label(memory, text="Counting\u2026", style="CardMuted.TLabel")
        self.cache_label.grid(row=0, column=0, sticky="w")
        self.cache_clear = ttk.Button(memory, text="Clear", command=self._clear_cache)
        self.cache_clear.grid(row=0, column=1, sticky="e")
        ttk.Label(
            memory,
            text="Translations are remembered so a rewatch is instant. Clear them to "
            "translate everything fresh next time.",
            style="CardMuted.TLabel",
            wraplength=470,
            justify="left",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        activity = self._section("Activity", row, stretch=True)
        self.rowconfigure(row, weight=1)
        row += 1

        activity.columnconfigure(0, weight=1)
        activity.rowconfigure(0, weight=1)

        self.log = tk.Text(
            activity, height=8, wrap="word", state="disabled",
            font=("Consolas", 9), relief="flat", borderwidth=0, highlightthickness=0,
            background=FIELD, foreground=TEXT, insertbackground=TEXT,
            selectbackground="#5b8cff", selectforeground="#ffffff", padx=8, pady=6,
        )
        self.log.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(activity, orient="vertical", command=self.log.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=scrollbar.set)

        footer = ttk.Frame(self)
        footer.grid(row=row, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(footer, text="Browser extension",
                   command=self._open_extension_folder).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(footer, text="Install VLC extension",
                   command=self._install_vlc).grid(row=0, column=1, padx=(0, 8))
        ttk.Label(footer, text=f"Settings: {self.config_data.path}",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.update_button = ttk.Button(
            footer,
            text="",
            command=lambda: webbrowser.open(updates.RELEASES_PAGE),
        )
        self.update_button.grid(row=0, column=3, sticky="e")
        self.update_button.grid_remove()
        footer.columnconfigure(2, weight=1)

    def _section(self, title: str, row: int, stretch: bool = False) -> ttk.Frame:
        outer = ttk.Frame(self, style="Card.TFrame", padding=(14, 12))
        outer.grid(row=row, column=0, sticky="nsew" if stretch else "ew", pady=(0, 10))
        outer.columnconfigure(0, weight=1)
        if stretch:
            outer.rowconfigure(1, weight=1)
        ttk.Label(outer, text=title.upper(), style="CardTitle.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        body = ttk.Frame(outer, style="Card.TFrame")
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)
        return body

    def _combo(self, parent, row, label, variable, values, on_change) -> ttk.Combobox:
        ttk.Label(parent, text=label, style="Card.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=3
        )
        combo = ttk.Combobox(parent, textvariable=variable, values=list(values),
                             state="readonly", width=28)
        combo.grid(row=row, column=1, sticky="ew", pady=3)
        combo.bind("<<ComboboxSelected>>", lambda _event: on_change())
        return combo

    def _entry(self, parent, row, label, variable, on_change, secret=False, suggestions=False):
        text = ttk.Label(parent, text=label, style="Card.TLabel")
        text.grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)

        # A Combobox is an Entry that also offers a list, so a typed name still works.
        if suggestions:
            entry = ttk.Combobox(parent, textvariable=variable, width=28)
            entry.bind("<<ComboboxSelected>>", lambda _event: on_change())
        else:
            entry = ttk.Entry(parent, textvariable=variable, width=30,
                              show="\u2022" if secret else "")

        entry.grid(row=row, column=1, sticky="ew", pady=3)
        entry.bind("<FocusOut>", lambda _event: on_change())
        entry.bind("<Return>", lambda _event: on_change())
        return text, entry

    # ------------------------------------------------------------------ state

    def _attach_logging(self) -> None:
        handler = LogQueueHandler(self.logs)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", datefmt="%H:%M:%S"))
        service_log = logging.getLogger("subtrans")
        service_log.setLevel(logging.INFO)
        service_log.addHandler(handler)

    def _source_code(self) -> str:
        choice = self.source_var.get()
        return "" if choice == "Detect automatically" else code_for(choice)

    def _load_into_widgets(self) -> None:
        cfg = self.config_data
        self.source_var.set(name_for(cfg.source_lang) if cfg.source_lang else "Detect automatically")
        self.target_var.set(name_for(cfg.target_lang))
        self.dual_var.set(cfg.dual)
        self.order_var.set(order_label(cfg.dual_order))
        self.engine_var.set(cfg.engine)
        self._render_engine_fields()

    def _render_engine_fields(self) -> None:
        engine = self.engine_var.get()
        settings = self.config_data.engines.get(engine, {})

        show(self.key_label, self.key_entry, visible=engine in NEEDS_KEY)
        show(self.model_label, self.model_entry, visible=engine in NEEDS_ENDPOINT)
        show(self.base_url_label, self.base_url_entry, visible=engine in NEEDS_ENDPOINT)
        show(self.ollama_frame, visible=engine == "ollama")
        if engine != "ollama":
            self.ollama_ready = False

        self.key_help.grid() if engine == "google" else self.key_help.grid_remove()
        self.key_hint.configure(
            text="A key is saved. Type a new one to replace it."
            if settings.get("api_key")
            else ""
        )
        if engine in NEEDS_KEY:
            self.key_hint.grid()
        else:
            self.key_hint.grid_remove()

        self.key_var.set("")
        self.model_var.set(settings.get("model", ""))
        self.base_url_var.set(settings.get("base_url", ""))

    def _on_engine_change(self) -> None:
        self.config_data.engine = self.engine_var.get()
        self._render_engine_fields()
        self._save()
        if self.engine_var.get() == "ollama":
            self.refresh_ollama(autostart=True)

    def _on_model_change(self) -> None:
        model = self.model_var.get().strip()
        if model == self.config_data.engines.get(self.engine_var.get(), {}).get("model"):
            return
        self._save(model=model)
        if self.engine_var.get() == "ollama":
            self.refresh_ollama()

    # ------------------------------------------------------------------- ollama

    @property
    def _ollama_settings(self) -> tuple[str, str]:
        settings = self.config_data.engines.get("ollama", {})
        return settings.get("base_url", ""), settings.get("model", "") or "qwen2.5:7b-instruct"

    def refresh_ollama(self, autostart: bool = False) -> None:
        if self.engine_var.get() != "ollama" or self.ollama_busy:
            return
        self.ollama_busy = True
        self.ollama_status.configure(text="Checking Ollama…", foreground=MUTED)
        threading.Thread(target=self._ollama_worker, args=(autostart,), daemon=True).start()

    def _ollama_worker(self, autostart: bool) -> None:
        base_url, model = self._ollama_settings
        state = ollama.status(base_url, model)

        # Starting the server is safe and quick; downloading gigabytes is not, so
        # that stays behind a button.
        if autostart and state.installed and not state.running:
            self.results.put(("ollama_status", "Starting Ollama…"))
            if ollama.start_server(base_url):
                state = ollama.status(base_url, model)

        if state.ready:
            self.results.put(("ollama_status", f"Loading {model}…"))
            ollama.warm_up(model, base_url)

        self.results.put(("ollama_state", state))

    def _start_ollama(self) -> None:
        if self.ollama_busy:
            return
        self.ollama_busy = True
        self.ollama_status.configure(text="Starting Ollama…", foreground=MUTED)
        threading.Thread(target=self._start_worker, daemon=True).start()

    def _start_worker(self) -> None:
        base_url, model = self._ollama_settings
        ollama.start_server(base_url)
        self.results.put(("ollama_state", ollama.status(base_url, model)))

    def _download_model(self) -> None:
        if self.ollama_busy:
            return
        self.ollama_busy = True
        self.ollama_progress.grid()
        self.ollama_progress.configure(value=0)
        threading.Thread(target=self._download_worker, daemon=True).start()

    def _download_worker(self) -> None:
        base_url, model = self._ollama_settings

        if not ollama.is_running(base_url) and not ollama.start_server(base_url):
            self.results.put(("ollama_state", ollama.status(base_url, model)))
            return

        def report(stage: str, completed: int, total: int) -> None:
            percent = (completed / total * 100) if total else 0.0
            self.results.put(("ollama_progress", (stage, percent, completed, total)))

        try:
            ollama.pull_model(model, base_url, report)
        except Exception as error:
            self.results.put(("ollama_error", str(error)))

        self.results.put(("ollama_state", ollama.status(base_url, model)))

    def _render_ollama_state(self, state: ollama.OllamaStatus) -> None:
        self.ollama_busy = False
        self.ollama_ready = state.ready
        self.ollama_progress.grid_remove()

        colour = GOOD if state.ready else WARN if state.installed else BAD
        self.ollama_status.configure(text=state.detail, foreground=colour)
        self.model_entry.configure(values=state.models)

        show(self.ollama_get, visible=not state.installed)
        show(self.ollama_start, visible=state.installed and not state.running)
        show(self.ollama_download, visible=state.running and not state.model_present)
        self._refresh_status()

    def _on_key_change(self) -> None:
        key = self.key_var.get().strip()
        if key:
            self._save(api_key=key)
            self.key_var.set("")

    def _save(self, **changes) -> None:
        cfg = self.config_data

        if "target_lang" in changes and changes["target_lang"]:
            cfg.target_lang = changes["target_lang"]
        if "source_lang" in changes:
            cfg.source_lang = changes["source_lang"] or None
        if "dual" in changes:
            cfg.dual = changes["dual"]
        if "dual_order" in changes:
            cfg.dual_order = changes["dual_order"]

        settings = cfg.engines.setdefault(cfg.engine, {})
        for key in ("api_key", "model", "base_url"):
            # An empty box means "leave what is stored alone", so the saved key
            # never has to be shown back to the user.
            if changes.get(key):
                settings[key] = changes[key]

        try:
            cfg.save()
        except OSError as error:
            self.detail.configure(text=f"Could not save settings: {error}", foreground=BAD)
            return

        self._render_engine_fields()
        self._flash_saved()
        self._refresh_status()

    def _flash_saved(self) -> None:
        self.saved_label.configure(text="Saved")
        if self.saved_after:
            self.after_cancel(self.saved_after)
        self.saved_after = self.after(1600, lambda: self.saved_label.configure(text=""))

    def _refresh_status(self) -> None:
        cfg = self.config_data

        if self.service.finished and not self.service.running:
            self.status.configure(text="Stopped", foreground=BAD)
            self.detail.configure(
                text=f"Could not listen on port {cfg.port}. Another copy may already be running.",
                foreground=BAD,
            )
            return

        if not self.service.running:
            self.status.configure(text="Starting…", foreground=MUTED)
            return

        if not cfg.is_ready():
            self.status.configure(text="Almost ready", foreground=WARN)
            self.detail.configure(
                text=f"Add an API key for {cfg.engine} and subtitles will start translating.",
                foreground=WARN,
            )
            return

        # Ollama needs no key, so configuration alone does not prove it can translate.
        if cfg.engine == "ollama" and not self.ollama_ready:
            self.status.configure(text="Almost ready", foreground=WARN)
            self.detail.configure(text=self.ollama_status.cget("text"), foreground=WARN)
            return

        source = name_for(cfg.source_lang) if cfg.source_lang else "any language"
        self.status.configure(text=f"Running — {source} to {name_for(cfg.target_lang)}",
                              foreground=GOOD)
        self.detail.configure(
            text=f"Using {cfg.engine}. Closing this window keeps it running in the tray.",
            foreground=MUTED,
        )

    # ------------------------------------------------------------------ actions

    def _run_test(self) -> None:
        if self.test_button.instate(["disabled"]):
            return

        typed = self.test_var.get().strip()
        # An empty box falls back to several lines, which also exercises batching.
        self.test_sources = [typed] if typed else list(SAMPLE_LINES)

        self.test_button.configure(state="disabled", text="Translating…")
        self.sample.configure(text="", foreground=TEXT)
        threading.Thread(target=self._test_worker, args=(self.test_sources,), daemon=True).start()

    def _update_worker(self) -> None:
        tag = updates.available_update(__version__)
        if tag:
            self.results.put(("update", tag))

    # ------------------------------------------------------------ saved translations

    def _cache_endpoint(self, path: str) -> str:
        return f"http://{self.config_data.host}:{self.config_data.port}{path}"

    def _refresh_cache_count(self) -> None:
        threading.Thread(target=self._cache_count_worker, daemon=True).start()

    def _cache_count_worker(self) -> None:
        try:
            with urllib.request.urlopen(self._cache_endpoint("/health"), timeout=10) as response:
                body = json.loads(response.read())
            self.results.put(("cache_count", int(body.get("cache", {}).get("entries", 0))))
        except Exception:
            # The count is a nicety; a failure here should not shout at the user.
            pass

    def _clear_cache(self) -> None:
        from tkinter import messagebox

        if self.cache_clear.instate(["disabled"]):
            return
        if not messagebox.askyesno(
            APP_NAME,
            "Forget every saved translation?\n\n"
            "Nothing is deleted from your videos. Subtitles you have already "
            "watched will simply be translated again the next time.",
        ):
            return

        self.cache_clear.configure(state="disabled")
        self.cache_label.configure(text="Clearing\u2026", foreground=MUTED)
        threading.Thread(target=self._clear_cache_worker, daemon=True).start()

    def _clear_cache_worker(self) -> None:
        request = urllib.request.Request(
            self._cache_endpoint("/cache/clear"), data=b"", method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = json.loads(response.read())
            self.results.put(("cache_cleared", int(body.get("cleared", 0))))
        except Exception as error:
            self.results.put(("cache_error", str(error)))

    def _render_cache_count(self, entries: int) -> None:
        if entries:
            plural = "line" if entries == 1 else "lines"
            self.cache_label.configure(text=f"{entries:,} {plural} remembered", foreground=MUTED)
        else:
            self.cache_label.configure(text="Nothing saved yet", foreground=MUTED)
        self.cache_clear.configure(state="normal" if entries else "disabled")

    def _test_label(self) -> str:
        """Name the engine and model, so a result still means something after switching."""
        engine = self.config_data.engine
        model = str(self.config_data.engine_settings(engine).get("model", "")).strip()
        return f"{engine} \u00b7 {model}" if model else engine

    def _test_worker(self, texts: list[str]) -> None:
        url = f"http://{self.config_data.host}:{self.config_data.port}/translate/lines"
        request = urllib.request.Request(
            url,
            data=json.dumps({"texts": texts}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                body = json.loads(response.read())
            if body.get("errors"):
                self.results.put(("error", body["errors"][0]))
            else:
                self.results.put(("sample", body["texts"]))
        except urllib.error.HTTPError as error:
            detail = _http_detail(error)
            self.results.put(("error", detail))
        except Exception as error:
            self.results.put(("error", str(error)))

    def _show_key_help(self) -> None:
        window = tk.Toplevel(self.root)
        window.title("Getting a Google key")
        window.transient(self.root)
        window.resizable(False, False)

        body = ttk.Frame(window, padding=16)
        body.grid()

        steps = (
            "1.  Sign in to the Google Cloud console and create a project.\n\n"
            "2.  Search for \u201cCloud Translation API\u201d and press Enable.\n\n"
            "3.  Turn on billing for the project. The first 500,000 characters\n"
            "     each month are free, which is roughly 30 to 40 episodes.\n\n"
            "4.  Open APIs & Services, then Credentials, then\n"
            "     Create credentials, then API key.\n\n"
            "5.  Copy the key and paste it into the API key box."
        )
        ttk.Label(body, text=steps, justify="left").grid(row=0, column=0, sticky="w")
        ttk.Button(body, text="Open the Google console",
                   command=lambda: webbrowser.open(GOOGLE_CONSOLE)).grid(
            row=1, column=0, sticky="w", pady=(14, 0)
        )
        ttk.Button(body, text="Close", command=window.destroy).grid(
            row=1, column=0, sticky="e", pady=(14, 0)
        )

    def _install_vlc(self) -> None:
        from tkinter import messagebox

        try:
            destination = install_vlc_extension()
        except OSError as error:
            messagebox.showerror(APP_NAME, f"Could not install the VLC extension.\n\n{error}")
            return
        messagebox.showinfo(
            APP_NAME,
            "VLC will see Kotoba after you restart it.\n\n"
            "Play a video that has a subtitle track inside the file, then open "
            "View → Kotoba and press Translate subtitles.\n\n"
            f"Installed to:\n{destination}",
        )

    def _open_extension_folder(self) -> None:
        path = str(extension_dir())
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except OSError as error:
            self.detail.configure(text=f"Could not open {path}: {error}", foreground=BAD)

    # ------------------------------------------------------------------ polling

    def _poll(self) -> None:
        while True:
            try:
                self._append_log(self.logs.get_nowait())
            except queue.Empty:
                break

        while True:
            try:
                kind, payload = self.results.get_nowait()
            except queue.Empty:
                break

            self._handle_result(kind, payload)

        # Once the service is up, ask it how much it remembers — just the once.
        if self.service.running and not self.cache_polled:
            self.cache_polled = True
            self._refresh_cache_count()

        self._refresh_status()
        self.after(400, self._poll)

    def _handle_result(self, kind: str, payload: object) -> None:
        if kind == "sample":
            self.test_button.configure(state="normal", text="Translate")
            body = "\n".join(
                f"{source}\n    \u2192  {translated}"
                for source, translated in zip(self.test_sources, payload)  # type: ignore[arg-type]
            )
            self.sample.configure(text=f"{self._test_label()}\n{body}", foreground=TEXT)

        elif kind == "error":
            self.test_button.configure(state="normal", text="Translate")
            self.sample.configure(text=str(payload), foreground=BAD)

        elif kind == "update":
            self.update_button.configure(text=f"Version {payload} is out — get it")
            self.update_button.grid()

        elif kind == "cache_count":
            self._render_cache_count(int(payload))  # type: ignore[arg-type]

        elif kind == "cache_cleared":
            self.cache_clear.configure(state="normal")
            self._render_cache_count(0)
            self._flash_saved()

        elif kind == "cache_error":
            self.cache_clear.configure(state="normal")
            self.cache_label.configure(text=f"Could not clear: {payload}", foreground=BAD)

        elif kind == "ollama_status":
            self.ollama_status.configure(text=str(payload), foreground=MUTED)

        elif kind == "ollama_progress":
            stage, percent, completed, total = payload  # type: ignore[misc]
            self.ollama_progress.configure(value=percent)
            self.ollama_status.configure(
                text=f"{stage} — {_size(completed)} of {_size(total)} ({percent:.0f}%)"
                if total
                else str(stage),
                foreground=MUTED,
            )

        elif kind == "ollama_error":
            self.ollama_busy = False
            self.ollama_progress.grid_remove()
            self.ollama_status.configure(text=str(payload), foreground=BAD)

        elif kind == "ollama_state":
            self._render_ollama_state(payload)  # type: ignore[arg-type]

    def _append_log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    # -------------------------------------------------------------------- tray

    def install_tray(self) -> None:
        """Put an icon in the tray, if this desktop has one.

        The callbacks arrive on pystray's thread, so they are handed straight
        back to Tk rather than touching widgets where they stand.
        """
        self.tray = Tray(
            logo_path(),
            on_open=lambda: self.root.after(0, self.show_window),
            on_quit=lambda: self.root.after(0, self.shutdown),
        )
        self.tray.start()

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def close_window(self) -> None:
        """What the window's X button does.

        Translation only works while the service is up, and someone who closes
        the window rarely means "stop translating". With nowhere to hide,
        though, hiding would strand the app with no way back.
        """
        if not (self.tray and self.tray.available):
            self.shutdown()
            return

        self.root.withdraw()
        if not self.mentioned_tray:
            self.mentioned_tray = True
            self.tray.notify("Still running, so subtitles keep working. Quit from here.")

    def shutdown(self) -> None:
        if self.tray:
            self.tray.stop()
        self.service.stop()
        self.root.destroy()


def code_for(name: str) -> str:
    for code, label in LANGUAGES:
        if label == name:
            return code
    return name


def name_for(code: str | None) -> str:
    for candidate, label in LANGUAGES:
        if candidate == code:
            return label
    return code or ""


def order_label(code: str) -> str:
    for candidate, label in DUAL_ORDERS:
        if candidate == code:
            return label
    return DUAL_ORDERS[0][1]


def order_code(label: str) -> str:
    for code, candidate in DUAL_ORDERS:
        if candidate == label:
            return code
    return DUAL_ORDERS[0][0]


def _size(byte_count: int) -> str:
    value = float(byte_count)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def show(*widgets: tk.Widget, visible: bool) -> None:
    for widget in widgets:
        widget.grid() if visible else widget.grid_remove()


def _http_detail(error: urllib.error.HTTPError) -> str:
    try:
        return json.loads(error.read()).get("detail", str(error))
    except Exception:
        return str(error)


def _repair_standard_streams() -> None:
    """A windowed build has no console, so sys.stdout and sys.stderr are None.

    Anything that writes to them, including logging's default handler, raises
    AttributeError on None and takes the whole program down before a window appears.
    """
    devnull = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = devnull
    if sys.stderr is None:
        sys.stderr = devnull


def _setup_logging() -> None:
    handlers: list[logging.Handler] = []
    try:
        handlers.append(logging.FileHandler(log_path(), encoding="utf-8"))
    except OSError:
        pass
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(name)s  %(message)s",
        handlers=handlers,
        force=True,
    )
    logging.getLogger("subtrans").setLevel(logging.INFO)


def _report_fatal(error: BaseException) -> None:
    logging.getLogger("subtrans").exception("startup failed", exc_info=error)
    try:
        from tkinter import messagebox

        messagebox.showerror(
            APP_NAME,
            f"Could not start.\n\n{error}\n\nDetails were written to:\n{log_path()}",
        )
    except Exception:
        pass


def main() -> None:
    _repair_standard_streams()
    _setup_logging()

    try:
        seed_config()

        config = load_config()
        if not config.path.is_file():
            config.save()

        # Copying the bundled extension out early means the folder exists before the
        # user goes looking for it.
        if is_frozen():
            extension_dir()

        root = tk.Tk()
        root.title(APP_NAME)
        root.minsize(620, 760)

        try:
            root.iconbitmap(default=str(icon_path()))
        except tk.TclError:
            # Only the picture on the title bar; not worth failing to start over.
            pass

        app = App(root, config)
        app.install_tray()
        root.protocol("WM_DELETE_WINDOW", app.close_window)
        root.mainloop()
    except Exception as error:
        _report_fatal(error)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
