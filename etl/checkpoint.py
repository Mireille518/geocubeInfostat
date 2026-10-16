"""Registre de migration (SQLite local).

Voir docs/architecture.md §4 pour le schéma et sa justification,
docs/decisions.md ADR-001 pour le choix de SQLite.

Ce module ne contient aucune logique d'extraction ni de chargement :
il ne fait que journaliser un état. Une relance doit toujours revérifier
l'état réel côté ClickHouse avant de faire confiance à ce registre.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS source_tables (
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    row_estimate INTEGER,
    size_bytes INTEGER,
    pk_columns TEXT,
    columns TEXT,
    geometry_columns TEXT,
    category TEXT,
    profiled_at TEXT,
    PRIMARY KEY (schema_name, table_name)
);

CREATE TABLE IF NOT EXISTS migration_tables (
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    target_database TEXT NOT NULL,
    target_table TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT 'MergeTree',
    order_by TEXT,
    partition_by TEXT,
    split_strategy TEXT NOT NULL,
    target_batch_rows INTEGER NOT NULL DEFAULT 5000000,
    enabled INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (schema_name, table_name)
);

CREATE TABLE IF NOT EXISTS table_runs (
    run_id TEXT PRIMARY KEY,
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    snapshot_id TEXT,
    started_at TEXT,
    finished_at TEXT,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES table_runs(run_id),
    schema_name TEXT NOT NULL,
    table_name TEXT NOT NULL,
    batch_index INTEGER NOT NULL,
    strategy TEXT NOT NULL,
    bounds TEXT NOT NULL,
    status TEXT NOT NULL,
    rows_extracted INTEGER,
    rows_loaded INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS batch_validations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id),
    check_name TEXT NOT NULL,
    source_value TEXT,
    dest_value TEXT,
    passed INTEGER NOT NULL,
    checked_at TEXT NOT NULL
);
"""

# Statuts valides d'un lot, dans leur ordre de progression attendu.
BATCH_STATUSES = (
    "planned",
    "extracting",
    "staged",
    "validated",
    "published",
    "failed",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class BatchRecord:
    batch_id: str
    run_id: str
    schema_name: str
    table_name: str
    batch_index: int
    strategy: str
    bounds: dict[str, Any]
    status: str
    rows_extracted: int | None = None
    rows_loaded: int | None = None
    attempts: int = 0
    last_error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "BatchRecord":
        return cls(
            batch_id=row["batch_id"],
            run_id=row["run_id"],
            schema_name=row["schema_name"],
            table_name=row["table_name"],
            batch_index=row["batch_index"],
            strategy=row["strategy"],
            bounds=json.loads(row["bounds"]),
            status=row["status"],
            rows_extracted=row["rows_extracted"],
            rows_loaded=row["rows_loaded"],
            attempts=row["attempts"],
            last_error=row["last_error"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
        )


class Registry:
    """Accès au registre de migration SQLite.

    N'effectue aucune opération réseau. `db_path=":memory:"` est accepté
    pour les tests.
    """

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Registry":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    # --- source_tables -----------------------------------------------

    def upsert_source_table(
        self,
        schema_name: str,
        table_name: str,
        *,
        row_estimate: int | None = None,
        size_bytes: int | None = None,
        pk_columns: list[str] | None = None,
        columns: list[dict[str, Any]] | None = None,
        geometry_columns: list[str] | None = None,
        category: str | None = None,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO source_tables
                    (schema_name, table_name, row_estimate, size_bytes,
                     pk_columns, columns, geometry_columns, category, profiled_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(schema_name, table_name) DO UPDATE SET
                    row_estimate=excluded.row_estimate,
                    size_bytes=excluded.size_bytes,
                    pk_columns=excluded.pk_columns,
                    columns=excluded.columns,
                    geometry_columns=excluded.geometry_columns,
                    category=excluded.category,
                    profiled_at=excluded.profiled_at
                """,
                (
                    schema_name,
                    table_name,
                    row_estimate,
                    size_bytes,
                    json.dumps(pk_columns or []),
                    json.dumps(columns or []),
                    json.dumps(geometry_columns or []),
                    category,
                    _now(),
                ),
            )

    # --- migration_tables ----------------------------------------------

    def upsert_migration_table(
        self,
        schema_name: str,
        table_name: str,
        *,
        target_database: str,
        target_table: str,
        split_strategy: str,
        engine: str = "MergeTree",
        order_by: str | None = None,
        partition_by: str | None = None,
        target_batch_rows: int = 5_000_000,
        enabled: bool = False,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO migration_tables
                    (schema_name, table_name, target_database, target_table,
                     engine, order_by, partition_by, split_strategy,
                     target_batch_rows, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(schema_name, table_name) DO UPDATE SET
                    target_database=excluded.target_database,
                    target_table=excluded.target_table,
                    engine=excluded.engine,
                    order_by=excluded.order_by,
                    partition_by=excluded.partition_by,
                    split_strategy=excluded.split_strategy,
                    target_batch_rows=excluded.target_batch_rows,
                    enabled=excluded.enabled
                """,
                (
                    schema_name,
                    table_name,
                    target_database,
                    target_table,
                    engine,
                    order_by,
                    partition_by,
                    split_strategy,
                    target_batch_rows,
                    int(enabled),
                ),
            )

    # --- table_runs ------------------------------------------------------

    def create_run(
        self, schema_name: str, table_name: str, snapshot_id: str | None = None
    ) -> str:
        run_id = str(uuid.uuid4())
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO table_runs
                    (run_id, schema_name, table_name, snapshot_id,
                     started_at, status)
                VALUES (?, ?, ?, ?, ?, 'planning')
                """,
                (run_id, schema_name, table_name, snapshot_id, _now()),
            )
        return run_id

    def finish_run(self, run_id: str, status: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE table_runs SET status = ?, finished_at = ? WHERE run_id = ?",
                (status, _now(), run_id),
            )

    # --- batches -----------------------------------------------------------

    def add_batches(
        self,
        run_id: str,
        schema_name: str,
        table_name: str,
        batches: list[tuple[int, str, dict[str, Any]]],
    ) -> list[str]:
        """batches: liste de (batch_index, strategy, bounds)."""
        batch_ids = []
        with self._tx() as conn:
            for batch_index, strategy, bounds in batches:
                batch_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO batches
                        (batch_id, run_id, schema_name, table_name, batch_index,
                         strategy, bounds, status, attempts)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', 0)
                    """,
                    (
                        batch_id,
                        run_id,
                        schema_name,
                        table_name,
                        batch_index,
                        strategy,
                        json.dumps(bounds),
                    ),
                )
                batch_ids.append(batch_id)
        return batch_ids

    def get_batch(self, batch_id: str) -> BatchRecord | None:
        row = self._conn.execute(
            "SELECT * FROM batches WHERE batch_id = ?", (batch_id,)
        ).fetchone()
        return BatchRecord.from_row(row) if row else None

    def list_batches(
        self,
        schema_name: str | None = None,
        table_name: str | None = None,
        status: str | None = None,
    ) -> list[BatchRecord]:
        query = "SELECT * FROM batches WHERE 1=1"
        params: list[Any] = []
        if schema_name is not None:
            query += " AND schema_name = ?"
            params.append(schema_name)
        if table_name is not None:
            query += " AND table_name = ?"
            params.append(table_name)
        if status is not None:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY batch_index"
        rows = self._conn.execute(query, params).fetchall()
        return [BatchRecord.from_row(r) for r in rows]

    def update_batch_status(
        self,
        batch_id: str,
        status: str,
        *,
        rows_extracted: int | None = None,
        rows_loaded: int | None = None,
        last_error: str | None = None,
        set_started: bool = False,
        set_finished: bool = False,
    ) -> None:
        if status not in BATCH_STATUSES:
            raise ValueError(f"statut de lot inconnu: {status}")
        fields = ["status = ?"]
        params: list[Any] = [status]
        if rows_extracted is not None:
            fields.append("rows_extracted = ?")
            params.append(rows_extracted)
        if rows_loaded is not None:
            fields.append("rows_loaded = ?")
            params.append(rows_loaded)
        if last_error is not None:
            fields.append("last_error = ?")
            params.append(last_error)
        if set_started:
            fields.append("started_at = ?")
            params.append(_now())
        if set_finished:
            fields.append("finished_at = ?")
            params.append(_now())
        params.append(batch_id)
        with self._tx() as conn:
            conn.execute(
                f"UPDATE batches SET {', '.join(fields)} WHERE batch_id = ?", params
            )

    def record_attempt(self, batch_id: str, error: str | None = None) -> int:
        with self._tx() as conn:
            conn.execute(
                "UPDATE batches SET attempts = attempts + 1, last_error = ? WHERE batch_id = ?",
                (error, batch_id),
            )
            row = conn.execute(
                "SELECT attempts FROM batches WHERE batch_id = ?", (batch_id,)
            ).fetchone()
            return row["attempts"]

    # --- batch_validations --------------------------------------------------

    def record_validation(
        self,
        batch_id: str,
        check_name: str,
        source_value: Any,
        dest_value: Any,
        passed: bool,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO batch_validations
                    (batch_id, check_name, source_value, dest_value, passed, checked_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    check_name,
                    json.dumps(source_value, default=str),
                    json.dumps(dest_value, default=str),
                    int(passed),
                    _now(),
                ),
            )

    def validations_for_batch(self, batch_id: str) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM batch_validations WHERE batch_id = ? ORDER BY id",
            (batch_id,),
        ).fetchall()
        return [dict(r) for r in rows]
