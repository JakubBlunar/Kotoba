"""Noticing when a newer build has been published.

The app is handed to people who would never think to check a releases page, so
it asks GitHub once at startup and mentions it in the window. Every failure is
silent: not knowing about an update is a smaller problem than an error box in
front of someone who only wanted to watch something.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Callable

REPO = "JakubBlunar/Kotoba"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"

#: Long enough for a slow connection, short enough not to delay a manual check.
TIMEOUT_SECONDS = 8


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """Turn "v1.2.3" into (1, 2, 3), or None if it is not a plain version.

    Anything with a suffix, such as a release candidate, is deliberately not
    understood: offering an unfinished build to this audience helps nobody.
    """
    if not text:
        return None

    cleaned = text.strip().lstrip("vV")
    if not cleaned:
        return None

    parts = cleaned.split(".")
    if not all(part.isdigit() for part in parts):
        return None

    return tuple(int(part) for part in parts)


def is_newer(candidate: str | None, current: str) -> bool:
    """Whether `candidate` is a release worth telling someone about."""
    new = parse_version(candidate)
    now = parse_version(current)
    if new is None or now is None:
        return False

    # Pad so 1.1 and 1.1.0 compare equal rather than by length.
    width = max(len(new), len(now))
    return new + (0,) * (width - len(new)) > now + (0,) * (width - len(now))


def fetch_latest_tag(opener: Callable[..., object] = urllib.request.urlopen) -> str | None:
    """The tag of the newest published release, or None if that cannot be learned."""
    request = urllib.request.Request(
        LATEST_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Kotoba"},
    )

    try:
        with opener(request, timeout=TIMEOUT_SECONDS) as response:  # type: ignore[operator]
            payload = json.loads(response.read())
    except Exception:
        # No network, no releases yet, rate limited, GitHub down: all the same
        # to someone who just wants to watch an episode.
        return None

    tag = payload.get("tag_name") if isinstance(payload, dict) else None
    return tag if isinstance(tag, str) else None


def available_update(current: str, opener: Callable[..., object] = urllib.request.urlopen):
    """The newer tag if one exists, otherwise None."""
    tag = fetch_latest_tag(opener)
    return tag if is_newer(tag, current) else None
