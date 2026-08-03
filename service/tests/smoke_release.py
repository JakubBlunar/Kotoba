"""Manual check: how the GitHub release build for a tag is getting on.

The release workflow is the only part of the project that cannot be exercised
locally, so this asks GitHub directly rather than leaving a tag to sit unwatched.

    python tests/smoke_release.py [tag]
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

REPO = "JakubBlunar/Kotoba"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "kotoba-release-check"}


def get(path: str):
    request = urllib.request.Request(f"https://api.github.com/repos/{REPO}/{path}", headers=HEADERS)
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())


def show_runs() -> bool:
    """Prints every recent run and answers whether any is still going."""
    runs = get("actions/runs?per_page=10")["workflow_runs"]
    if not runs:
        print("  no workflow runs yet")
        return False

    busy = False
    for run in runs:
        conclusion = run["conclusion"] or "-"
        print(f"  {run['name']:<10} {run['event']:<12} {run['status']:<12} {conclusion:<12} {run['head_branch']}")
        if run["status"] != "completed":
            busy = True
    return busy


def show_release(tag: str) -> None:
    try:
        release = get(f"releases/tags/{tag}")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            print(f"  no release published for {tag} yet")
            return
        raise

    print(f"  {release['name']}  ({'draft' if release['draft'] else 'published'})")
    for asset in release["assets"]:
        print(f"    {asset['name']:<20} {asset['size'] / 1_048_576:>6.1f} MB  {asset['download_count']} downloads")
    if not release["assets"]:
        print("    no assets attached, which defeats the point of the release")


def main() -> int:
    tag = sys.argv[1] if len(sys.argv) > 1 else "v1.0.0"
    deadline = time.time() + 15 * 60

    while True:
        print("workflow runs:")
        busy = show_runs()
        print(f"\nrelease {tag}:")
        show_release(tag)

        if not busy or time.time() > deadline:
            return 0

        print("\nstill running; checking again in 30s\n")
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
