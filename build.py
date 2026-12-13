"""Packages the app into a single .exe plus a zip of the extension.

    python build.py

Produces dist/Kotoba.exe and dist/extension.zip. The extension is also
bundled inside the executable, which unpacks it to a stable folder on first run, so the
zip is only a convenience for installing it separately.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVICE = ROOT / "service"
EXTENSION = ROOT / "extension"
ASSETS = ROOT / "assets"
PACKAGING = ROOT / "packaging"
DIST = ROOT / "dist"
WORK = ROOT / "build"

APP_NAME = "Kotoba"

# Nothing here belongs in the shipped extension folder.
EXTENSION_EXCLUDES = {"tests", "node_modules", ".git"}


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is not installed. Install it with:")
        print(f"    {sys.executable} -m pip install pyinstaller")
        raise SystemExit(1)


def make_icon() -> Path | None:
    icon = ASSETS / "icon.ico"
    script = ASSETS / "make_icon.py"
    if not icon.is_file() and script.is_file():
        print("generating icon…")
        subprocess.run([sys.executable, str(script)], check=True)
    return icon if icon.is_file() else None


def clean() -> None:
    for folder in (DIST, WORK):
        if folder.exists():
            shutil.rmtree(folder)


def staged_extension() -> Path:
    """A copy of the extension without the development-only files."""
    staged = WORK / "extension"
    if staged.exists():
        shutil.rmtree(staged)
    shutil.copytree(
        EXTENSION,
        staged,
        ignore=shutil.ignore_patterns(*EXTENSION_EXCLUDES),
    )
    return staged


def run_pyinstaller(icon: Path | None, extension: Path) -> None:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--name", APP_NAME,
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--distpath", str(DIST),
        "--workpath", str(WORK / "pyinstaller"),
        "--specpath", str(WORK),
        "--paths", str(SERVICE),
        "--add-data", f"{extension}{os.pathsep}extension",
        # Ships the build already pointed at the right translator; see config.seed_config.
        "--add-data", f"{PACKAGING / 'first-run-config.toml'}{os.pathsep}.",
        # The window and the tray draw themselves from these at runtime; the
        # icon compiled into the .exe only covers Explorer and the taskbar.
        "--add-data", f"{ASSETS / 'icon.png'}{os.pathsep}.",
        "--add-data", f"{ASSETS / 'icon.ico'}{os.pathsep}.",
        "--add-data", f"{ROOT / 'vlc'}{os.pathsep}vlc",
        # uvicorn resolves its loop and protocol implementations by name at runtime,
        # so static analysis alone does not find them.
        "--collect-submodules", "uvicorn",
        "--hidden-import", "anyio._backends._asyncio",
    ]
    if icon:
        command += ["--icon", str(icon)]
    command.append(str(SERVICE / "gui.py"))

    print("running PyInstaller...\n")
    subprocess.run(command, check=True)


def zip_extension(extension: Path) -> Path:
    archive = DIST / "extension.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for item in sorted(extension.rglob("*")):
            if item.is_file():
                bundle.write(item, item.relative_to(extension.parent))
    return archive


def main() -> None:
    ensure_pyinstaller()
    icon = make_icon()
    clean()

    extension = staged_extension()
    run_pyinstaller(icon, extension)
    archive = zip_extension(extension)

    executable = DIST / f"{APP_NAME}.exe"
    if not executable.is_file():
        matches = list(DIST.glob("*.exe")) or list(DIST.glob(APP_NAME))
        executable = matches[0] if matches else executable

    print("\nDone.\n")
    if executable.is_file():
        print(f"  {executable}    ({executable.stat().st_size / 1_048_576:.1f} MB)")
    print(f"  {archive}    ({archive.stat().st_size / 1024:.0f} KB)")

    print("\nSend the .exe on its own. The extension travels inside it and")
    print("unpacks on first run, so the zip is only for installing it separately.")


if __name__ == "__main__":
    main()
