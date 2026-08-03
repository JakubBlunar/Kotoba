"""A system tray icon, so closing the window does not stop the translating.

Leaving a window open for an entire evening is a poor deal for something that
only needs to exist in the background, but the service has to keep running for
subtitles to work. The tray is the usual answer to that.

pystray owns an event loop of its own and runs on its own thread, so every menu
callback has to hop back onto Tk's thread before it touches a widget. Callers
pass in functions that already do that.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

try:
    import pystray
    from PIL import Image
except Exception:  # pragma: no cover - a headless machine has no tray to offer
    # Not only ImportError: pystray chooses a backend while being imported and
    # gives up loudly when there is no desktop, such as on a CI runner.
    pystray = None
    Image = None


class Tray:
    """A tray icon, or a harmless stand-in when the platform has no tray.

    Every method is safe to call either way, so the window does not have to
    know which of the two it ended up with.
    """

    def __init__(
        self,
        image_path: Path,
        on_open: Callable[[], None],
        on_quit: Callable[[], None],
        title: str = "Kotoba",
    ) -> None:
        self._icon = None

        if pystray is None or not Path(image_path).is_file():
            return

        menu = pystray.Menu(
            # The default item is what a double click on the icon runs.
            pystray.MenuItem("Open Kotoba", lambda *_: on_open(), default=True),
            pystray.MenuItem("Quit", lambda *_: on_quit()),
        )

        try:
            self._icon = pystray.Icon("kotoba", Image.open(image_path), title, menu)
        except Exception:
            self._icon = None

    @property
    def available(self) -> bool:
        """Whether hiding the window would actually leave a way back to it."""
        return self._icon is not None

    def start(self) -> None:
        if not self._icon:
            return
        try:
            self._icon.run_detached()
        except Exception:
            # Better to lose the tray than to lose the window it belongs to.
            self._icon = None

    def stop(self) -> None:
        if not self._icon:
            return
        try:
            self._icon.stop()
        except Exception:
            pass
        self._icon = None

    def notify(self, message: str, title: str = "Kotoba") -> None:
        if not self._icon:
            return
        try:
            self._icon.notify(message, title)
        except Exception:
            # Balloon notifications are a courtesy and not worth a crash.
            pass
