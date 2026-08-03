from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep SUBTRANS_* variables out of the tests.

    Environment overrides deliberately beat config.toml, so anything exported in the
    developer's shell would otherwise change what the config tests see.
    """
    for name in list(os.environ):
        if name.startswith("SUBTRANS_"):
            monkeypatch.delenv(name, raising=False)
