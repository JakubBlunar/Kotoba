"""Manual check: build the whole window once and tear it down.

Importing gui.py proves very little; most mistakes only show up when the widgets
are actually created and the first render runs.

    python tests/smoke_gui.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Keep the real config and the usual port out of the way before gui is imported.
_temp = tempfile.mkdtemp(prefix="subtrans-gui-smoke-")
os.environ["SUBTRANS_CONFIG"] = str(Path(_temp) / "config.toml")
os.environ["SUBTRANS_PORT"] = "8799"

import tkinter as tk  # noqa: E402

import gui  # noqa: E402


def main() -> int:
    root = tk.Tk()
    root.withdraw()

    app = gui.App(root, gui.load_config())

    # Wait for the background service, otherwise every status reads "Starting".
    for _ in range(200):
        root.update()
        if app.service.running or app.service.finished:
            break
        time.sleep(0.05)

    for engine in ("google", "ollama", "openai", "pseudo"):
        app.engine_var.set(engine)
        app.config_data.engine = engine
        app._render_engine_fields()
        app._refresh_status()
        root.update()
        print(f"{engine:8} -> {app.status.cget('text')}  |  {app.detail.cget('text')[:70]}")

    app.engine_var.set("ollama")
    app.config_data.engine = "ollama"
    app.config_data.engines.setdefault("ollama", {})["model"] = "translategemma:12b"
    print(f"\ntest box prefilled with: {app.test_var.get()!r}")
    print(f"results are labelled    : {app._test_label()}")

    app.test_var.set("  ")
    app._run_test()
    print(f"a blank box falls back to {len(app.test_sources)} lines")

    app.test_var.set("Custom line to compare models.")
    app.test_button.configure(state="normal")
    app._run_test()
    print(f"a typed line sends       : {app.test_sources}")

    # The saved-translations count and its Clear button both go through the
    # running service, so exercise that round trip the way the window does.
    import urllib.request

    base = f"http://{app.config_data.host}:{app.config_data.port}"

    def post_json(path, payload):
        request = urllib.request.Request(
            f"{base}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def cache_entries():
        with urllib.request.urlopen(f"{base}/health", timeout=10) as response:
            return json.loads(response.read())["cache"]["entries"]

    post_json("/translate/lines", {"texts": ["one", "two", "three"]})
    print(f"\nremembered after translating : {cache_entries()} lines")

    cleared = post_json("/cache/clear", {})["cleared"]
    print(f"clear removed                : {cleared} lines")
    print(f"remembered after clearing    : {cache_entries()} lines")

    # The tray is the only way back to a window that has been closed, so check
    # the round trip rather than just that the icon was created.
    app.install_tray()
    print(f"\ntray available          : {app.tray.available}")

    app.close_window()
    root.update()
    print(f"closing the window hides it: {root.state()!r}")

    app.show_window()
    root.update()
    print(f"the tray brings it back    : {root.state()!r}")

    app.shutdown()
    print("\nwindow built and closed cleanly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
