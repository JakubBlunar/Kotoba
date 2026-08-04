"""Manual check: the retry and clear-cache paths against a running service.

Proves the two moving parts of the "translate it again" feature end to end:
a refresh re-translates instead of returning the cached line, and clearing
empties the store. Point it at whichever port the app is on.

    python tests/smoke_retry.py [base_url]
"""

from __future__ import annotations

import json
import sys
import urllib.request

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nWhere are you going?\n"


def post(base: str, path: str, payload: dict) -> dict:
    request = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def health(base: str) -> dict:
    with urllib.request.urlopen(f"{base}/health", timeout=10) as response:
        return json.loads(response.read())


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
    print(f"talking to {base}\n")

    first = post(base, "/translate/subtitle", {"content": VTT})
    print(f"first pass  : {first['translated_count']} translated, {first['cached_count']} cached")

    cached = post(base, "/translate/subtitle", {"content": VTT})
    print(f"second pass : {cached['translated_count']} translated, {cached['cached_count']} cached")

    again = post(base, "/translate/subtitle", {"content": VTT, "refresh": True})
    print(f"with refresh: {again['translated_count']} translated, {again['cached_count']} cached")

    print(f"\nremembered  : {health(base)['cache']['entries']} lines")
    cleared = post(base, "/cache/clear", {})
    print(f"clear removed: {cleared['cleared']} lines")
    print(f"remembered  : {health(base)['cache']['entries']} lines")

    ok = (
        first["translated_count"] == 1
        and cached["cached_count"] == 1
        and again["translated_count"] == 1
        and again["cached_count"] == 0
        and cleared["cleared"] >= 1
        and health(base)["cache"]["entries"] == 0
    )
    print("\nOK" if ok else "\nsomething is off")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
