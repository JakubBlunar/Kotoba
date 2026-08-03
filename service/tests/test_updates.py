import json
from io import BytesIO
from pathlib import Path

from subtrans import __version__, updates

ROOT = Path(__file__).resolve().parents[2]


class FakeResponse(BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def answering(payload, status_ok=True):
    def opener(_request, timeout=None):
        if not status_ok:
            raise OSError("404")
        return FakeResponse(json.dumps(payload).encode())

    return opener


def test_a_plain_version_is_understood():
    assert updates.parse_version("v1.2.3") == (1, 2, 3)
    assert updates.parse_version("1.2.3") == (1, 2, 3)
    assert updates.parse_version("2") == (2,)


def test_anything_unfinished_or_odd_is_not_a_version():
    assert updates.parse_version("v1.2.3-rc1") is None
    assert updates.parse_version("latest") is None
    assert updates.parse_version("") is None
    assert updates.parse_version(None) is None


def test_a_higher_release_counts_as_newer():
    assert updates.is_newer("v1.1.0", "1.0.0")
    assert updates.is_newer("v2.0.0", "1.9.9")
    assert updates.is_newer("v1.0.1", "1.0.0")


def test_the_same_or_older_release_does_not():
    assert not updates.is_newer("v1.0.0", "1.0.0")
    assert not updates.is_newer("v0.9.0", "1.0.0")


def test_trailing_zeroes_do_not_invent_an_update():
    """A 1.1 tag against a 1.1.0 build must stay quiet."""
    assert not updates.is_newer("v1.1", "1.1.0")
    assert not updates.is_newer("v1.1.0", "1.1")


def test_an_unparsable_tag_is_never_offered():
    assert not updates.is_newer("nightly", "1.0.0")
    assert not updates.is_newer(None, "1.0.0")


def test_a_newer_release_is_reported():
    opener = answering({"tag_name": "v1.4.0"})
    assert updates.available_update("1.0.0", opener) == "v1.4.0"


def test_the_current_release_is_not_reported():
    opener = answering({"tag_name": "v1.0.0"})
    assert updates.available_update("1.0.0", opener) is None


def test_a_failure_to_reach_github_is_silent():
    """No network must look the same as no update, never like an error."""
    assert updates.available_update("1.0.0", answering({}, status_ok=False)) is None


def test_a_reply_that_makes_no_sense_is_ignored():
    assert updates.available_update("1.0.0", answering(["not", "a", "release"])) is None
    assert updates.available_update("1.0.0", answering({"tag_name": 7})) is None


def test_the_extension_and_the_app_ship_the_same_version():
    """Left to drift, the two disagree and nobody notices until a user reports
    an update notice that never goes away."""
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))

    assert manifest["version"] == __version__


def test_our_own_version_is_one_the_update_check_understands():
    assert updates.parse_version(__version__) is not None
