"""``memory.*`` — sqlite + FTS5 keyed value store, one DB per workspace.

The DB lives next to the workspace ``disk/`` so it's captured by snapshots and
survives stop/restore. Connections are short-lived and per-call to keep
threading semantics trivial — the workspace MCP server is single-threaded, so
this is a performance non-issue at the prototype's scale.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


MAX_LIMIT = 100
DEFAULT_LIMIT = 10


@dataclass(frozen=True)
class MemoryHit:
    key: str
    value: str
    score: float

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "value": self.value, "score": self.score}


def _escape_like(value: str) -> str:
    """Escape ``%``, ``_``, and ``\\`` so they're matched literally with ESCAPE '\\\\'."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalise_limit(limit: int) -> int:
    """Clamp ``limit`` into a safe positive range."""
    if not isinstance(limit, int) or limit <= 0:
        return DEFAULT_LIMIT
    return min(limit, MAX_LIMIT)


class MemoryTool:
    """Per-workspace keyed memory backed by sqlite + FTS5 over values."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    created_at REAL NOT NULL DEFAULT (strftime('%s', 'now')),
                    updated_at REAL NOT NULL DEFAULT (strftime('%s', 'now'))
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS kv_fts USING fts5(
                    key UNINDEXED,
                    value,
                    tokenize='porter'
                );
                """
            )

    def set(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO kv(key, value) VALUES(?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value=excluded.value,
                    updated_at=strftime('%s', 'now')
                """,
                (key, value),
            )
            conn.execute("DELETE FROM kv_fts WHERE key = ?", (key,))
            conn.execute("INSERT INTO kv_fts(key, value) VALUES(?, ?)", (key, value))

    def get(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
            return None if row is None else row["value"]

    def delete(self, key: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM kv WHERE key = ?", (key,))
            conn.execute("DELETE FROM kv_fts WHERE key = ?", (key,))

    def keys(self, prefix: str | None = None) -> list[str]:
        with self._connect() as conn:
            if prefix:
                rows = conn.execute(
                    "SELECT key FROM kv WHERE key LIKE ? ESCAPE '\\' ORDER BY key",
                    (_escape_like(prefix) + "%",),
                ).fetchall()
            else:
                rows = conn.execute("SELECT key FROM kv ORDER BY key").fetchall()
            return [r["key"] for r in rows]

    def search(self, query: str, limit: int = DEFAULT_LIMIT) -> list[MemoryHit]:
        if not query.strip():
            return []
        bounded_limit = _normalise_limit(limit)
        with self._connect() as conn:
            try:
                rows = conn.execute(
                    """
                    SELECT key, value, bm25(kv_fts) AS score
                    FROM kv_fts
                    WHERE kv_fts MATCH ?
                    ORDER BY score
                    LIMIT ?
                    """,
                    (query, bounded_limit),
                ).fetchall()
            except sqlite3.OperationalError:
                # Malformed FTS5 expression — fall back to escaped LIKE substring
                # match so a wildcard-y user query doesn't blow up the agent.
                rows = conn.execute(
                    """
                    SELECT key, value, 0.0 AS score
                    FROM kv
                    WHERE value LIKE ? ESCAPE '\\'
                    LIMIT ?
                    """,
                    (f"%{_escape_like(query)}%", bounded_limit),
                ).fetchall()
            # bm25 returns lower-is-better; flip sign so larger = better.
            return [
                MemoryHit(key=r["key"], value=r["value"], score=-float(r["score"])) for r in rows
            ]
