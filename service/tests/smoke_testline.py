"""Manual check: exactly what the app's "Translate a test line" button does.

    python tests/smoke_testline.py
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

SAMPLE_LINES = [
    "I never thought it would end like this.",
    "Don't worry about me. Just keep going.",
    "You have gotten stronger since we last met.",
]


def main() -> int:
    port = sys.argv[1] if len(sys.argv) > 1 else "8765"
    url = f"http://127.0.0.1:{port}/translate/lines"

    request = urllib.request.Request(
        url,
        data=json.dumps({"texts": SAMPLE_LINES}).encode(),
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            body = json.loads(response.read())
    except urllib.error.HTTPError as error:
        print(f"HTTP {error.code}")
        print(error.read().decode(errors="replace")[:1000])
        return 1
    except Exception as error:
        print(f"{type(error).__name__}: {error}")
        return 1

    out = Path(__file__).resolve().parent / "testline-result.txt"
    out.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"errors: {body.get('errors')}")
    print(f"translated={body.get('translated_count')} cached={body.get('cached_count')} "
          f"failed={body.get('failed_count')}")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
