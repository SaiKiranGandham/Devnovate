"""SQLite desk state: the queue, resolutions, and the local memory stand-in."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._memory_conn: sqlite3.Connection | None = None
        if self.path == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
        else:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def connect(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            return self._memory_conn
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _session(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            with conn:
                yield conn
        finally:
            if self._memory_conn is None:
                conn.close()

    def close(self) -> None:
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _init(self) -> None:
        with self._session() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    resolution_action TEXT,
                    resolution_note TEXT,
                    resolution_source TEXT,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT
                );
                CREATE TABLE IF NOT EXISTS memories (
                    document_id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    context TEXT,
                    metadata TEXT,
                    memory_type TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def seed_cases(self, cases: list[dict]) -> None:
        with self._session() as conn:
            existing = conn.execute("SELECT COUNT(*) AS n FROM cases").fetchone()["n"]
            if existing:
                return
            now = utcnow()
            for case in cases:
                conn.execute(
                    "INSERT INTO cases (id, payload, status, created_at) VALUES (?, ?, 'open', ?)",
                    (case["id"], json.dumps(case), now),
                )

    def list_cases(self) -> list[dict]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT payload, status, resolution_action, resolution_note, resolution_source, resolved_at "
                "FROM cases ORDER BY rowid"
            ).fetchall()
        return [self._row_to_case(row) for row in rows]

    def get_case(self, case_id: str) -> dict | None:
        with self._session() as conn:
            row = conn.execute(
                "SELECT payload, status, resolution_action, resolution_note, resolution_source, resolved_at "
                "FROM cases WHERE id = ?",
                (case_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_case(row)

    def add_case(self, case: dict) -> dict:
        with self._session() as conn:
            conn.execute(
                "INSERT INTO cases (id, payload, status, created_at) VALUES (?, ?, 'open', ?)",
                (case["id"], json.dumps(case), utcnow()),
            )
        stored = self.get_case(case["id"])
        assert stored is not None
        return stored

    def resolve(self, case_id: str, action: str, note: str, source: str) -> dict:
        with self._session() as conn:
            cur = conn.execute(
                """
                UPDATE cases
                SET status = 'resolved',
                    resolution_action = ?,
                    resolution_note = ?,
                    resolution_source = ?,
                    resolved_at = ?
                WHERE id = ?
                """,
                (action, note, source, utcnow(), case_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Unknown case: {case_id}")
        stored = self.get_case(case_id)
        assert stored is not None
        return stored

    def reset_queue(self, cases: list[dict]) -> None:
        with self._session() as conn:
            conn.execute("DELETE FROM cases")
        self.seed_cases(cases)

    def upsert_memory(
        self,
        document_id: str,
        content: str,
        context: str,
        metadata: dict,
        memory_type: str = "experience",
    ) -> None:
        with self._session() as conn:
            conn.execute(
                """
                INSERT INTO memories (document_id, content, context, metadata, memory_type, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    content = excluded.content,
                    context = excluded.context,
                    metadata = excluded.metadata,
                    memory_type = excluded.memory_type,
                    created_at = excluded.created_at
                """,
                (document_id, content, context, json.dumps(metadata), memory_type, utcnow()),
            )

    def list_memories(self) -> list[dict]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT document_id, content, context, metadata, memory_type, created_at "
                "FROM memories ORDER BY rowid DESC"
            ).fetchall()
        out = []
        for row in rows:
            out.append(
                {
                    "document_id": row["document_id"],
                    "text": row["content"],
                    "context": row["context"] or "",
                    "metadata": json.loads(row["metadata"] or "{}"),
                    "type": row["memory_type"],
                    "created_at": row["created_at"],
                }
            )
        return out

    def clear_memories(self) -> None:
        with self._session() as conn:
            conn.execute("DELETE FROM memories")

    def get_meta(self, key: str) -> str | None:
        with self._session() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else row["value"]

    def set_meta(self, key: str, value: str) -> None:
        with self._session() as conn:
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    @staticmethod
    def _row_to_case(row: sqlite3.Row) -> dict:
        case = json.loads(row["payload"])
        facts = case.get("facts") or {}
        case.update(facts)
        case["status"] = row["status"]
        case["resolution_action"] = row["resolution_action"]
        case["resolution_note"] = row["resolution_note"]
        case["resolution_source"] = row["resolution_source"]
        case["resolved_at"] = row["resolved_at"]
        return case
