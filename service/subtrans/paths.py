"""Where things live, which differs between running from source and running as an .exe."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_FOLDER_NAME = "Kotoba"

#: What the folder was called before the app was named, kept so an existing
#: install keeps its settings and, more importantly, its translation cache.
LEGACY_FOLDER_NAME = "SubtitleTranslator"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Read-only files shipped with the program.

    A PyInstaller one-file build unpacks itself into a temporary directory and points
    `sys._MEIPASS` at it.
    """
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Settings, the translation cache, the log and the unpacked extension.

    This must not sit inside the bundle: the temporary unpack directory is deleted when
    the program exits, which would throw away the API key and cache on every run.
    """
    if not is_frozen():
        return Path(__file__).resolve().parent.parent

    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")

    folder = root / APP_FOLDER_NAME
    adopt_legacy_folder(root / LEGACY_FOLDER_NAME, folder)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def adopt_legacy_folder(legacy: Path, folder: Path) -> None:
    """Carry an older install's data over to the renamed folder.

    Only ever done when there is nothing to overwrite, so a half-finished move
    or a manual copy is never made worse.
    """
    if folder.exists() or not legacy.is_dir():
        return
    try:
        legacy.rename(folder)
    except OSError:
        # Starting fresh loses the cache but is better than failing to start.
        pass


def extension_dir() -> Path:
    """The folder to point Chrome's "Load unpacked" at.

    When frozen, the extension is copied out of the bundle to a stable location, because
    Chrome remembers the path and would lose it when the temporary directory disappears.
    """
    if not is_frozen():
        return bundle_dir().parent / "extension"

    target = data_dir() / "extension"
    source = bundle_dir() / "extension"
    if source.is_dir():
        try:
            shutil.copytree(source, target, dirs_exist_ok=True)
        except OSError:
            # An older copy is better than none if the files are somehow locked.
            pass
    return target


def logo_path() -> Path:
    """The PNG the tray icon is drawn from."""
    return _asset("icon.png")


def icon_path() -> Path:
    """The ICO Windows draws the window and taskbar button with."""
    return _asset("icon.ico")


def _asset(name: str) -> Path:
    if is_frozen():
        return bundle_dir() / name
    return bundle_dir().parent / "assets" / name


def vlc_extension_source() -> Path:
    """The Lua file VLC loads from its extensions folder."""
    if is_frozen():
        return bundle_dir() / "vlc" / "kotoba.lua"
    return bundle_dir().parent / "vlc" / "kotoba.lua"


def vlc_extensions_dir() -> Path:
    """Where VLC looks for per-user Lua extensions on this operating system."""
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return root / "vlc" / "lua" / "extensions"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "org.videolan.vlc" / "lua" / "extensions"
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / "vlc" / "lua" / "extensions"


def install_vlc_extension() -> Path:
    """Copy the bundled extension to the folder VLC reads on startup."""
    source = vlc_extension_source()
    if not source.is_file():
        raise FileNotFoundError(f"VLC extension is missing from the app: {source}")
    destination_dir = vlc_extensions_dir()
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / "kotoba.lua"
    shutil.copyfile(source, destination)
    return destination


def log_path() -> Path:
    return data_dir() / "kotoba.log"
