"""The icons are generated rather than drawn by hand, so nothing stops someone
changing a size in make_icon.py and shipping a build that references a file that
was never written. Chrome refuses to load an extension whose manifest points at a
missing icon, which would strand the person installing it.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXTENSION = ROOT / "extension"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def manifest() -> dict:
    return json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))


def declared_icons() -> set[str]:
    data = manifest()
    icons = dict(data.get("icons", {}))
    icons.update(data.get("action", {}).get("default_icon", {}))
    return set(icons.values())


def test_the_manifest_declares_icons_at_all():
    assert declared_icons(), "a toolbar with no icon shows a grey placeholder"


def test_every_icon_the_manifest_names_is_really_there():
    missing = [name for name in declared_icons() if not (EXTENSION / name).is_file()]

    assert not missing, f"run assets/make_icon.py: {missing}"


def test_the_icons_are_pngs_of_the_size_they_claim():
    for name in sorted(declared_icons()):
        data = (EXTENSION / name).read_bytes()
        assert data.startswith(PNG_MAGIC), f"{name} is not a PNG"

        # Width and height sit at a fixed offset in the IHDR chunk.
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        expected = int(Path(name).stem.split("-")[-1])

        assert (width, height) == (expected, expected), f"{name} is {width}x{height}"


def test_the_app_keeps_an_icon_and_a_logo_for_the_window_and_the_tray():
    assets = ROOT / "assets"

    assert (assets / "icon.ico").is_file(), "the window and taskbar icon"
    assert (assets / "icon.png").is_file(), "what the tray icon is drawn from"
