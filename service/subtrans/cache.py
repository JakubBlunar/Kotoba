from __future__ import annotations

import asyncio
import hashlib
import sqlite3
import time
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS translations (
    key         TEXT PRIMARY KEY,
    variant     TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source_text TEXT NOT NULL,
    translated  TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS translations_variant ON translations (variant);
"""


class TranslationCache:
    """Per-line translation memory.

    Keeping it at line granularity rather than per file means rewinding, re-watching
    and recaps all come back for free, and repeated stock phrases only ever cost once.
    """

    def __init__(self, path: Path, enabled: bool = True) -> None:
        self.path = path
        self.enabled = enabled
        self._lock = asyncio.Lock()
        self._connection: sqlite3.Connection | None = None

    def open(self) -> None:
        if not self.enabled or self._connection is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.executescript(_SCHEMA)
        self._connection.commit()

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    @staticmethod
    def make_key(variant: str, source_lang: str | None, target_lang: str, text: str) -> str:
        digest = hashlib.sha256()
        digest.update(f"{variant}\x00{source_lang or 'auto'}\x00{target_lang}\x00{text}".encode())
        return digest.hexdigest()

    async def get_many(
        self,
        variant: str,
        source_lang: str | None,
        target_lang: str,
        texts: list[str],
    ) -> dict[str, str]:
        if not self.enabled or self._connection is None or not texts:
            return {}

        keys = {
            self.make_key(variant, source_lang, target_lang, text): text
            for text in dict.fromkeys(texts)
        }

        async with self._lock:
            rows = await asyncio.to_thread(self._select, list(keys))

        return {keys[key]: translated for key, translated in rows if key in keys}

    async def put_many(
        self,
        variant: str,
        source_lang: str | None,
        target_lang: str,
        pairs: dict[str, str],
    ) -> None:
        if not self.enabled or self._connection is None or not pairs:
            return

        now = time.time()
        rows = [
            (
                self.make_key(variant, source_lang, target_lang, source),
                variant,
                target_lang,
                source,
                translated,
                now,
            )
            for source, translated in pairs.items()
        ]

        async with self._lock:
            await asyncio.to_thread(self._insert, rows)

    async def stats(self) -> dict[str, int]:
        if not self.enabled or self._connection is None:
            return {"entries": 0}
        async with self._lock:
            count = await asyncio.to_thread(
                lambda: self._connection.execute(  # type: ignore[union-attr]
                    "SELECT COUNT(*) FROM translations"
                ).fetchone()[0]
            )
        return {"entries": int(count)}

    async def clear(self) -> int:
        """Forget every translation, so a bad batch can be redone from scratch.

        Returns how many were dropped. A disabled or unopened cache holds nothing
        and reports zero rather than failing.
        """
        if not self.enabled or self._connection is None:
            return 0
        async with self._lock:
            return await asyncio.to_thread(self._delete_all)

    def _delete_all(self) -> int:
        assert self._connection is not None
        # Count first: SQLite's unqualified DELETE takes a shortcut that leaves
        # cursor.rowcount unreliable, so it cannot be trusted for the total.
        count = self._connection.execute("SELECT COUNT(*) FROM translations").fetchone()[0]
        self._connection.execute("DELETE FROM translations")
        self._connection.commit()
        return int(count)

    def _select(self, keys: list[str]) -> list[tuple[str, str]]:
        assert self._connection is not None
        found: list[tuple[str, str]] = []
        # SQLite caps host parameters per statement, so read in slices.
        for start in range(0, len(keys), 400):
            chunk = keys[start : start + 400]
            placeholders = ",".join("?" * len(chunk))
            found.extend(
                self._connection.execute(
                    f"SELECT key, translated FROM translations WHERE key IN ({placeholders})",
                    chunk,
                ).fetchall()
            )
        return found

    def _insert(self, rows: list[tuple[str, str, str, str, str, float]]) -> None:
        assert self._connection is not None
        self._connection.executemany(
            "INSERT OR REPLACE INTO translations "
            "(key, variant, target_lang, source_text, translated, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            rows,
        )
        self._connection.commit()
