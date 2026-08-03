"""Generates the Kotoba mark: the application icon, the tray icon and the
extension's toolbar icons.

The letterform is drawn from oriented rectangles rather than set in a typeface.
That keeps the build free of both an image library and a font file, and a K is
three straight strokes, so nothing is lost by drawing it directly. Flat stroke
ends and a single weight give it the geometric-sans look of a modern logo.

Run it directly to regenerate everything after changing the design below.

    python assets/make_icon.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

ICON = HERE / "icon.ico"
LOGO = HERE / "icon.png"
EXTENSION_ICONS = ROOT / "extension" / "icons"

#: Sizes inside the .ico. Windows picks whichever fits the context.
ICO_SIZES = (256, 64, 48, 32, 16)

#: What Chrome asks for: toolbar, extensions page, and the store listing.
EXTENSION_SIZES = (16, 32, 48, 128)

#: The tray and any documentation use this one.
LOGO_SIZE = 256

SUPERSAMPLE = 4

TOP_COLOUR = (0x6E, 0x9B, 0xFF)
BOTTOM_COLOUR = (0x33, 0x4E, 0xC8)
MARK_COLOUR = (0xFF, 0xFF, 0xFF)

TILE_MARGIN = 0.03
TILE_RADIUS = 0.22

# The K, in fractions of the tile, with y running downwards. The arm and the leg
# start just inside the stem so the three strokes read as one letter.
STROKE = 0.100
STEM_X = 0.335
CAP_TOP = 0.265
CAP_BOTTOM = 0.735
JUNCTION = (0.355, 0.500)
ARM_END = (0.665, 0.265)
LEG_END = (0.685, 0.735)

STROKES = (
    ((STEM_X, CAP_TOP), (STEM_X, CAP_BOTTOM)),
    (JUNCTION, ARM_END),
    (JUNCTION, LEG_END),
)


def inside_rounded_square(x: float, y: float, left: float, top: float,
                          right: float, bottom: float, radius: float) -> bool:
    if x < left or x > right or y < top or y > bottom:
        return False

    # Only the four corner boxes need the distance check.
    cx = left + radius if x < left + radius else right - radius if x > right - radius else x
    cy = top + radius if y < top + radius else bottom - radius if y > bottom - radius else y
    if cx == x and cy == y:
        return True
    return (x - cx) ** 2 + (y - cy) ** 2 <= radius * radius


def inside_stroke(x: float, y: float, start: tuple[float, float],
                  end: tuple[float, float], half_width: float) -> bool:
    """Inside an oriented rectangle.

    Clamping the projection to the segment rather than measuring distance to it
    is what gives flat ends; the distance form would round every terminal off.
    """
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if not length_squared:
        return False

    along = ((x - start[0]) * dx + (y - start[1]) * dy) / length_squared
    if along < 0.0 or along > 1.0:
        return False

    px, py = start[0] + along * dx, start[1] + along * dy
    return (x - px) ** 2 + (y - py) ** 2 <= half_width * half_width


def on_mark(x: float, y: float, size: int) -> bool:
    half_width = STROKE * size / 2
    return any(
        inside_stroke(
            x, y,
            (start[0] * size, start[1] * size),
            (end[0] * size, end[1] * size),
            half_width,
        )
        for start, end in STROKES
    )


def render(size: int) -> bytes:
    margin = size * TILE_MARGIN
    radius = size * TILE_RADIUS
    left, top = margin, margin
    right, bottom = size - margin - 1, size - margin - 1

    step = 1.0 / SUPERSAMPLE
    samples = SUPERSAMPLE * SUPERSAMPLE
    pixels = bytearray()

    for row in range(size):
        blend = row / max(1, size - 1)
        background = tuple(
            round(TOP_COLOUR[i] + (BOTTOM_COLOUR[i] - TOP_COLOUR[i]) * blend)
            for i in range(3)
        )

        for column in range(size):
            covered = 0
            marked = 0
            for sub_y in range(SUPERSAMPLE):
                y = row + (sub_y + 0.5) * step
                for sub_x in range(SUPERSAMPLE):
                    x = column + (sub_x + 0.5) * step
                    if not inside_rounded_square(x, y, left, top, right, bottom, radius):
                        continue
                    covered += 1
                    if on_mark(x, y, size):
                        marked += 1

            if not covered:
                pixels += b"\x00\x00\x00\x00"
                continue

            weight = marked / covered
            colour = tuple(
                round(background[i] + (MARK_COLOUR[i] - background[i]) * weight)
                for i in range(3)
            )
            pixels += bytes(colour) + bytes([round(255 * covered / samples)])

    return bytes(pixels)


def encode_png(size: int, pixels: bytes) -> bytes:
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    stride = size * 4
    scanlines = b"".join(
        b"\x00" + pixels[row * stride : (row + 1) * stride] for row in range(size)
    )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(scanlines, 9))
        + chunk(b"IEND", b"")
    )


def encode_ico(images: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)

    entries = b""
    payload = b""
    for size, data in images:
        # A dimension of 256 is recorded as 0 in the directory entry.
        entries += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset
        )
        offset += len(data)
        payload += data

    return header + entries + payload


def main() -> None:
    drawn: dict[int, bytes] = {}

    def png(size: int) -> bytes:
        if size not in drawn:
            drawn[size] = encode_png(size, render(size))
        return drawn[size]

    ICON.write_bytes(encode_ico([(size, png(size)) for size in ICO_SIZES]))
    print(f"wrote {ICON.relative_to(ROOT)}  ({ICON.stat().st_size:,} bytes)")

    LOGO.write_bytes(png(LOGO_SIZE))
    print(f"wrote {LOGO.relative_to(ROOT)}  ({LOGO.stat().st_size:,} bytes)")

    EXTENSION_ICONS.mkdir(parents=True, exist_ok=True)
    for size in EXTENSION_SIZES:
        target = EXTENSION_ICONS / f"icon-{size}.png"
        target.write_bytes(png(size))
        print(f"wrote {target.relative_to(ROOT)}  ({target.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
