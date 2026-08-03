"""Manual check: the update notice, against the real repository.

The unit tests feed the checker a canned GitHub response, which proves the
parsing but not that REPO points at a repository that exists or that the tags
there look the way the parser expects.

    python tests/smoke_updates.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from subtrans import __version__, updates  # noqa: E402


def main() -> int:
    print(f"this build   : {__version__}")
    print(f"asking about : {updates.REPO}")

    latest = updates.fetch_latest_tag()
    print(f"latest tag   : {latest or 'none found'}")

    if latest is None:
        print("\nNo release yet, or the repository name is wrong. Nobody would")
        print("ever be told about an update.")
        return 1

    newer = updates.available_update(__version__)
    print(f"notice shown : {newer or 'none, which is right when running the latest'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
