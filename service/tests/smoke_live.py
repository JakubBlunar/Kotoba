"""Hits a running service over real HTTP. Run `python run.py` first, then this."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"

SAMPLE = (
    "WEBVTT\n\n"
    "00:00:01.000 --> 00:00:03.500\n"
    "Where are you going?\n\n"
    "00:00:04.000 --> 00:00:06.000\n"
    "<i>Nowhere in particular.</i>\n"
)


def post(path: str, payload: dict) -> dict:
    request = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        return json.loads(response.read())


def main() -> int:
    try:
        with urllib.request.urlopen(f"{BASE}/health", timeout=10) as response:
            health = json.loads(response.read())
    except urllib.error.URLError as exc:
        print(f"no service at {BASE}: {exc}")
        return 1

    print(f"engine={health['engine']}  target={health['target_lang']}  cache={health['cache']}")

    result = post("/translate/subtitle", {"content": SAMPLE, "url": "https://example.test/ep1.vtt"})
    print(
        f"format={result['format']}  lines={result['line_count']}  "
        f"translated={result['translated_count']}  cached={result['cached_count']}  "
        f"failed={result['failed_count']}"
    )
    if result["errors"]:
        print("errors:", result["errors"])

    print("-" * 60)
    print(result["content"])
    print("-" * 60)

    again = post("/translate/subtitle", {"content": SAMPLE})
    print(f"second pass served from cache: {again['cached_count']}/{again['line_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
