from __future__ import annotations

import sqlite3
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path

from recovery.models import ScanResult


class ScanResultStore:
    """Keep scan results and selection state in a private temporary SQLite database."""

    def __init__(self) -> None:
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="openrescue-results-")
        database_path = Path(self._temporary_directory.name) / "results.sqlite3"
        self._database_path = database_path
        self._connection = sqlite3.connect(database_path, check_same_thread=False)
        self._lock = threading.RLock()
        self._pending_inserts = 0
        self._closed = False
        with self._lock:
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.execute(
                """
                CREATE TABLE results (
                    id INTEGER PRIMARY KEY,
                    path TEXT,
                    name TEXT NOT NULL,
                    extension TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    source_path TEXT,
                    confidence TEXT,
                    sha256 TEXT,
                    offset INTEGER,
                    selected INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            self._connection.execute("CREATE INDEX results_mode_name ON results(mode, name)")
            self._connection.commit()

    def clear(self) -> None:
        with self._lock:
            self._connection.execute("DELETE FROM results")
            self._connection.commit()
            self._pending_inserts = 0

    def add(self, result: ScanResult) -> int:
        with self._lock:
            cursor = self._connection.execute(
                """
                INSERT INTO results (
                    path, name, extension, size, mode, source_path, confidence, sha256, offset
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.path,
                    result.name,
                    result.extension,
                    result.size,
                    result.mode,
                    result.source_path,
                    result.confidence,
                    result.sha256,
                    result.offset,
                ),
            )
            self._pending_inserts += 1
            if self._pending_inserts >= 500:
                self._connection.commit()
                self._pending_inserts = 0
            if cursor.lastrowid is None:
                raise sqlite3.DatabaseError("The result row was not assigned an identifier.")
            return cursor.lastrowid

    def commit(self) -> None:
        with self._lock:
            self._connection.commit()
            self._pending_inserts = 0

    def count(
        self, mode: str, query: str = "", recovered_only: bool = False
    ) -> int:
        where, values = self._filter(mode, query)
        if recovered_only:
            if mode != "recovered":
                raise ValueError("The recovered-only filter applies to recovery results.")
            where += " AND path IS NOT NULL"
        with self._lock:
            row = self._connection.execute(
                f"SELECT COUNT(*) FROM results WHERE {where}", values
            ).fetchone()
        return int(row[0])

    def page(
        self,
        mode: str,
        query: str,
        limit: int,
        offset: int,
        recovered_only: bool = False,
    ) -> list[ScanResult]:
        where, values = self._filter(mode, query)
        if recovered_only:
            if mode != "recovered":
                raise ValueError("The recovered-only filter applies to recovery results.")
            where += " AND path IS NOT NULL"
        with self._lock:
            rows = self._connection.execute(
                f"""
                SELECT id, path, name, extension, size, mode, source_path,
                       confidence, sha256, offset, selected
                FROM results
                WHERE {where}
                ORDER BY id
                LIMIT ? OFFSET ?
                """,
                (*values, limit, offset),
            ).fetchall()
        return [self._result(row) for row in rows]

    def set_selected(self, result_id: int, selected: bool) -> None:
        with self._lock:
            self._connection.execute(
                "UPDATE results SET selected = ? WHERE id = ? AND mode = 'recovered' AND path IS NULL",
                (int(selected), result_id),
            )
            self._connection.commit()

    def set_selection(self, mode: str, query: str, selected: bool) -> int:
        where, values = self._filter(mode, query)
        if mode == "recovered":
            where += " AND path IS NULL"
        with self._lock:
            cursor = self._connection.execute(
                f"UPDATE results SET selected = ? WHERE {where}",
                (int(selected), *values),
            )
            self._connection.commit()
            return cursor.rowcount

    def selected_count(self, mode: str = "recovered") -> int:
        condition = " AND path IS NULL" if mode == "recovered" else ""
        with self._lock:
            row = self._connection.execute(
                f"SELECT COUNT(*) FROM results WHERE mode = ? AND selected = 1{condition}",
                (mode,),
            ).fetchone()
        return int(row[0])

    def selected_recovery_candidates(self) -> Iterator[ScanResult]:
        reader = sqlite3.connect(self._database_path)
        try:
            cursor = reader.execute(
                """
                SELECT id, path, name, extension, size, mode, source_path,
                       confidence, sha256, offset, selected
                FROM results
                WHERE mode = 'recovered' AND selected = 1 AND path IS NULL
                ORDER BY id
                """
            )
            while True:
                rows = cursor.fetchmany(100)
                if not rows:
                    break
                for row in rows:
                    yield self._result(row)
        finally:
            reader.close()

    def set_saved_path(self, result_id: int, path: str) -> None:
        with self._lock:
            self._connection.execute(
                "UPDATE results SET path = ?, selected = 0 WHERE id = ?",
                (path, result_id),
            )
            self._connection.commit()

    def close(self) -> None:
        if self._closed:
            return
        with self._lock:
            self._connection.close()
            self._closed = True
        self._temporary_directory.cleanup()

    @staticmethod
    def _filter(mode: str, query: str) -> tuple[str, tuple[str, ...]]:
        if not query:
            return "mode = ?", (mode,)
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        return (
            "mode = ? AND (name LIKE ? ESCAPE '\\' OR path LIKE ? ESCAPE '\\' OR extension LIKE ? ESCAPE '\\')",
            (mode, pattern, pattern, pattern),
        )

    @staticmethod
    def _result(row: tuple[object, ...]) -> ScanResult:
        result_id = row[0]
        size = row[4]
        if not isinstance(result_id, int) or not isinstance(size, int):
            raise sqlite3.DatabaseError("A stored result has an invalid identifier or size.")
        return ScanResult(
            result_id=result_id,
            path=row[1] if isinstance(row[1], str) else None,
            name=str(row[2]),
            extension=str(row[3]),
            size=size,
            mode=str(row[5]),
            source_path=row[6] if isinstance(row[6], str) else None,
            confidence=row[7] if isinstance(row[7], str) else None,
            sha256=row[8] if isinstance(row[8], str) else None,
            offset=row[9] if isinstance(row[9], int) else None,
            selected=bool(row[10]),
        )
