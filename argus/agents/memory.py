"""Persistent schema memory.

This is the component that distinguishes ARGUS from a stateless Text-to-SQL
pipeline. Everything the explorer derives is written here as a *hypothesis*: a
statement about the schema, the evidence behind it, a confidence, and a status
that moves as queries succeed or fail.

A later question against the same database reads its schema knowledge back out
of this store instead of re-exploring, and only re-derives the parts that drift
detection has marked stale.

The store is a local SQLite file, entirely separate from the database being
explored (which ARGUS only ever opens read-only).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from ..models import (
    ColumnProfile,
    EvidenceSource,
    Hypothesis,
    HypothesisKind,
    HypothesisStatus,
    Relationship,
    SchemaSnapshot,
    TableProfile,
    utcnow,
)

SCHEMA_VERSION = 1

# How far one query moves a belief's confidence. A failure moves it further
# than a success: a wrong join usually still executes, so success says
# little, while a failure that implicates the belief says more.
CONFIRMATION_STEP = 0.02
REFUTATION_STEP = 0.15

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS databases (
    database_id      TEXT PRIMARY KEY,
    dialect          TEXT NOT NULL,
    url              TEXT,
    fingerprint      TEXT,
    snapshot         TEXT,
    first_seen_at    TEXT NOT NULL,
    last_explored_at TEXT NOT NULL,
    exploration_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS hypotheses (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    database_id   TEXT NOT NULL,
    kind          TEXT NOT NULL,
    subject       TEXT NOT NULL,
    statement     TEXT NOT NULL,
    confidence    REAL NOT NULL,
    status        TEXT NOT NULL,
    evidence      TEXT NOT NULL,
    confirmations INTEGER NOT NULL DEFAULT 0,
    refutations   INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE (database_id, kind, subject)
);

CREATE INDEX IF NOT EXISTS idx_hyp_db     ON hypotheses (database_id);
CREATE INDEX IF NOT EXISTS idx_hyp_status ON hypotheses (database_id, status);

CREATE TABLE IF NOT EXISTS fingerprints (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    database_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    tables      TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fp_db ON fingerprints (database_id, id DESC);

CREATE TABLE IF NOT EXISTS query_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    database_id TEXT NOT NULL,
    question    TEXT NOT NULL,
    sql         TEXT,
    succeeded   INTEGER NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 1,
    error       TEXT,
    tables_used TEXT NOT NULL,
    trace       TEXT,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_log_db ON query_log (database_id, id DESC);
"""


class Memory:
    """Thread-safe SQLite-backed store for schema knowledge."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._initialise()

    def _initialise(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.execute(
                "INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            self._conn.commit()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------- databases

    def register_database(
        self, database_id: str, dialect: str, url: str | None = None
    ) -> None:
        now = utcnow()
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO databases
                    (database_id, dialect, url, first_seen_at, last_explored_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (database_id) DO UPDATE SET
                    dialect = excluded.dialect,
                    url = COALESCE(excluded.url, databases.url)
                """,
                (database_id, dialect, url, now, now),
            )

    def known_databases(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT d.database_id, d.dialect, d.url, d.fingerprint,
                       d.first_seen_at, d.last_explored_at, d.exploration_count,
                       (SELECT COUNT(*) FROM hypotheses h
                         WHERE h.database_id = d.database_id) AS hypothesis_count
                FROM databases d
                ORDER BY d.last_explored_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def forget_database(self, database_id: str) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM hypotheses WHERE database_id = ?", (database_id,))
            conn.execute("DELETE FROM fingerprints WHERE database_id = ?", (database_id,))
            conn.execute("DELETE FROM query_log WHERE database_id = ?", (database_id,))
            conn.execute("DELETE FROM databases WHERE database_id = ?", (database_id,))

    # -------------------------------------------------------------- snapshots

    def save_snapshot(self, snapshot: SchemaSnapshot, url: str | None = None) -> None:
        """Persist a full exploration result and record its fingerprint."""
        payload = json.dumps(snapshot.to_dict())
        table_prints = json.dumps(
            {t.qualified_name: t.fingerprint for t in snapshot.tables}, sort_keys=True
        )
        now = utcnow()
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO databases
                    (database_id, dialect, url, fingerprint, snapshot,
                     first_seen_at, last_explored_at, exploration_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT (database_id) DO UPDATE SET
                    dialect = excluded.dialect,
                    url = COALESCE(excluded.url, databases.url),
                    fingerprint = excluded.fingerprint,
                    snapshot = excluded.snapshot,
                    last_explored_at = excluded.last_explored_at,
                    exploration_count = databases.exploration_count + 1
                """,
                (
                    snapshot.database_id,
                    snapshot.dialect,
                    url,
                    snapshot.fingerprint,
                    payload,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO fingerprints (database_id, fingerprint, tables, recorded_at)
                VALUES (?, ?, ?, ?)
                """,
                (snapshot.database_id, snapshot.fingerprint, table_prints, now),
            )

    def load_snapshot(self, database_id: str) -> SchemaSnapshot | None:
        """Rebuild the most recent snapshot for a database, or ``None``."""
        with self._lock:
            row = self._conn.execute(
                "SELECT snapshot FROM databases WHERE database_id = ?", (database_id,)
            ).fetchone()
        if row is None or not row["snapshot"]:
            return None
        return snapshot_from_dict(json.loads(row["snapshot"]))

    def last_fingerprint(self, database_id: str) -> tuple[str, dict[str, str]] | None:
        """The most recently recorded (global, per-table) fingerprints."""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT fingerprint, tables FROM fingerprints
                WHERE database_id = ? ORDER BY id DESC LIMIT 1
                """,
                (database_id,),
            ).fetchone()
        if row is None:
            return None
        return row["fingerprint"], json.loads(row["tables"])

    def fingerprint_history(self, database_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT fingerprint, recorded_at FROM fingerprints
                WHERE database_id = ? ORDER BY id DESC LIMIT ?
                """,
                (database_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------ hypotheses

    def upsert_hypothesis(self, hypothesis: Hypothesis) -> int:
        """Insert or update one hypothesis, keyed on (database, kind, subject).

        A fresh exploration supplies new *evidence*; queries supplied
        *experience*, recorded as the hypothesis's confirmation and
        refutation counts. Re-exploring must keep both, rather than letting
        either one win outright:

        * A belief from the catalog (``hypothesis.status`` CONFIRMED, e.g. a
          declared key) is authoritative and is stored as given.
        * An inferred belief takes the freshly inferred confidence, adjusted
          by its execution history with the same steps queries apply
          (+0.02 per confirmation, -0.15 per refutation). So a refutation is
          not erased by the next exploration, and a confirmation no longer
          pins a belief at its old confidence when the evidence weakens.
          Its CONFIRMED or REFUTED status, earned by queries, is kept.
        * A STALE belief was invalidated by a schema change, so its old
          experience no longer applies: it is re-derived from the fresh
          evidence alone (its counts are kept as history).
        """
        now = utcnow()
        with self._tx() as conn:
            existing = conn.execute(
                """
                SELECT id, confidence, status, confirmations, refutations
                FROM hypotheses
                WHERE database_id = ? AND kind = ? AND subject = ?
                """,
                (hypothesis.database_id, hypothesis.kind.value, hypothesis.subject),
            ).fetchone()

            if existing is None:
                cursor = conn.execute(
                    """
                    INSERT INTO hypotheses
                        (database_id, kind, subject, statement, confidence, status,
                         evidence, confirmations, refutations, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        hypothesis.database_id,
                        hypothesis.kind.value,
                        hypothesis.subject,
                        json.dumps(hypothesis.statement, sort_keys=True),
                        hypothesis.confidence,
                        hypothesis.status.value,
                        json.dumps(hypothesis.evidence),
                        hypothesis.confirmations,
                        hypothesis.refutations,
                        now,
                        now,
                    ),
                )
                hypothesis.id = int(cursor.lastrowid)
                return hypothesis.id

            status = hypothesis.status.value
            confidence = hypothesis.confidence
            learned = (
                HypothesisStatus.CONFIRMED.value,
                HypothesisStatus.REFUTED.value,
            )
            if (
                hypothesis.status != HypothesisStatus.CONFIRMED
                and existing["status"] != HypothesisStatus.STALE.value
            ):
                confidence = min(
                    0.99,
                    max(
                        0.05,
                        hypothesis.confidence
                        + CONFIRMATION_STEP * existing["confirmations"]
                        - REFUTATION_STEP * existing["refutations"],
                    ),
                )
                if existing["status"] in learned:
                    status = existing["status"]
            conn.execute(
                """
                UPDATE hypotheses
                SET statement = ?, confidence = ?, status = ?, evidence = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(hypothesis.statement, sort_keys=True),
                    confidence,
                    status,
                    json.dumps(hypothesis.evidence),
                    now,
                    existing["id"],
                ),
            )
            hypothesis.id = int(existing["id"])
            return hypothesis.id

    def record_snapshot_hypotheses(self, snapshot: SchemaSnapshot) -> int:
        """Write every belief implied by a snapshot into memory."""
        written = 0
        for table in snapshot.tables:
            if table.primary_key:
                self.upsert_hypothesis(
                    Hypothesis(
                        database_id=snapshot.database_id,
                        kind=HypothesisKind.PRIMARY_KEY,
                        subject=table.name,
                        statement={
                            "table": table.name,
                            "columns": table.primary_key,
                        },
                        confidence=0.99,
                        status=HypothesisStatus.CONFIRMED,
                        evidence=["Declared in the database catalog."],
                    )
                )
                written += 1

            for col in table.columns:
                if col.distinct_count and col.distinct_count <= 25 and col.example_values:
                    self.upsert_hypothesis(
                        Hypothesis(
                            database_id=snapshot.database_id,
                            kind=HypothesisKind.VALUE_DOMAIN,
                            subject=col.qualified_name,
                            statement={
                                "column": col.qualified_name,
                                "distinct_count": col.distinct_count,
                                "examples": col.example_values,
                                "nullable": col.nullable,
                            },
                            confidence=0.9 if col.distinct_is_exact else 0.7,
                            status=HypothesisStatus.PROPOSED,
                            evidence=[
                                f"Only {col.distinct_count} distinct value(s) observed."
                            ],
                        )
                    )
                    written += 1

        for rel in snapshot.relationships:
            self.upsert_hypothesis(
                Hypothesis(
                    database_id=snapshot.database_id,
                    kind=HypothesisKind.FOREIGN_KEY,
                    subject=rel.key,
                    statement=rel.to_dict(),
                    confidence=rel.confidence,
                    status=(
                        HypothesisStatus.CONFIRMED
                        if rel.declared
                        else HypothesisStatus.PROPOSED
                    ),
                    evidence=[rel.notes] if rel.notes else [],
                )
            )
            written += 1
        return written

    def hypotheses(
        self,
        database_id: str,
        *,
        kind: HypothesisKind | None = None,
        status: HypothesisStatus | None = None,
        min_confidence: float = 0.0,
        limit: int | None = None,
    ) -> list[Hypothesis]:
        sql = ["SELECT * FROM hypotheses WHERE database_id = ? AND confidence >= ?"]
        params: list[Any] = [database_id, min_confidence]
        if kind is not None:
            sql.append("AND kind = ?")
            params.append(kind.value)
        if status is not None:
            sql.append("AND status = ?")
            params.append(status.value)
        sql.append("ORDER BY confidence DESC, subject ASC")
        if limit is not None:
            sql.append("LIMIT ?")
            params.append(limit)

        with self._lock:
            rows = self._conn.execute(" ".join(sql), params).fetchall()
        return [Hypothesis.from_row(dict(r)) for r in rows]

    def mark_confirmed(self, database_id: str, subjects: Sequence[str]) -> int:
        """Record that a successful query relied on these beliefs."""
        if not subjects:
            return 0
        now = utcnow()
        placeholders = ",".join("?" for _ in subjects)
        with self._tx() as conn:
            cursor = conn.execute(
                f"""
                UPDATE hypotheses
                SET status = ?,
                    confirmations = confirmations + 1,
                    confidence = MIN(0.99, confidence + ?),
                    updated_at = ?
                WHERE database_id = ? AND subject IN ({placeholders})
                  AND status != ?
                """,
                [
                    HypothesisStatus.CONFIRMED.value,
                    CONFIRMATION_STEP,
                    now,
                    database_id,
                    *subjects,
                    HypothesisStatus.STALE.value,
                ],
            )
            return cursor.rowcount

    def mark_refuted(self, database_id: str, subjects: Sequence[str]) -> int:
        """Record that a query relying on these beliefs failed.

        Confidence decays rather than collapsing, because one failed query is
        weak evidence -- the SQL may simply have been wrong for other reasons.
        A belief only flips to REFUTED once it has failed twice.
        """
        if not subjects:
            return 0
        now = utcnow()
        placeholders = ",".join("?" for _ in subjects)
        with self._tx() as conn:
            cursor = conn.execute(
                f"""
                UPDATE hypotheses
                SET refutations = refutations + 1,
                    confidence = MAX(0.05, confidence - ?),
                    status = CASE
                        WHEN refutations + 1 >= 2 THEN ?
                        ELSE status
                    END,
                    updated_at = ?
                WHERE database_id = ? AND subject IN ({placeholders})
                """,
                [
                    REFUTATION_STEP,
                    HypothesisStatus.REFUTED.value,
                    now,
                    database_id,
                    *subjects,
                ],
            )
            return cursor.rowcount

    def mark_stale(self, database_id: str, tables: Sequence[str]) -> list[int]:
        """Mark every hypothesis touching one of these tables as stale.

        Subjects name tables in three shapes: ``orders`` (primary key),
        ``orders.status`` (a column, or the child side of a foreign key), and
        ``...->orders.id`` (the parent side). Matching exactly those, rather
        than any subject containing the name, keeps a change to ``order``
        from staling what is known about ``orders``.
        """
        matches = []
        for table in tables:
            escaped = _escape_like(table)
            matches.append((table, f"{escaped}.%", f"%->{escaped}.%"))
        return self._stale_where(database_id, matches)

    def mark_stale_columns(
        self, database_id: str, columns: Sequence[tuple[str, str]]
    ) -> list[int]:
        """Mark stale only the hypotheses that mention one of these columns.

        ``columns`` are ``(table, column)`` pairs. A column's subjects are
        ``orders.status`` (the column itself, or a foreign key's child side)
        and ``...->orders.status`` (the parent side). Beliefs about the rest
        of the table, such as its other columns and their relationships, are
        left alone; a primary-key change is reported at table level and goes
        through :meth:`mark_stale` instead.
        """
        matches = []
        for table, column in columns:
            name = f"{table}.{column}"
            escaped = _escape_like(name)
            matches.append((name, f"{escaped}->%", f"%->{escaped}"))
        return self._stale_where(database_id, matches)

    def _stale_where(
        self, database_id: str, matches: Sequence[tuple[str, str, str]]
    ) -> list[int]:
        """Stale hypotheses whose subject equals the first item of a match or
        is LIKE either of the other two (escaped with a backslash)."""
        if not matches:
            return []
        affected: list[int] = []
        now = utcnow()
        with self._tx() as conn:
            for exact, first, second in matches:
                rows = conn.execute(
                    """
                    SELECT id FROM hypotheses
                    WHERE database_id = ?
                      AND (subject = ? OR subject LIKE ? ESCAPE '\\'
                           OR subject LIKE ? ESCAPE '\\')
                      AND status != ?
                    """,
                    (database_id, exact, first, second, HypothesisStatus.STALE.value),
                ).fetchall()
                ids = [int(r["id"]) for r in rows]
                if not ids:
                    continue
                placeholders = ",".join("?" for _ in ids)
                conn.execute(
                    f"""
                    UPDATE hypotheses SET status = ?, updated_at = ?
                    WHERE id IN ({placeholders})
                    """,
                    [HypothesisStatus.STALE.value, now, *ids],
                )
                affected.extend(ids)
        return sorted(set(affected))

    def stats(self, database_id: str) -> dict[str, Any]:
        with self._lock:
            by_status = self._conn.execute(
                """
                SELECT status, COUNT(*) AS n FROM hypotheses
                WHERE database_id = ? GROUP BY status
                """,
                (database_id,),
            ).fetchall()
            by_kind = self._conn.execute(
                """
                SELECT kind, COUNT(*) AS n FROM hypotheses
                WHERE database_id = ? GROUP BY kind
                """,
                (database_id,),
            ).fetchall()
            queries = self._conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(succeeded), 0) AS ok
                FROM query_log WHERE database_id = ?
                """,
                (database_id,),
            ).fetchone()
            db_row = self._conn.execute(
                "SELECT exploration_count, last_explored_at FROM databases WHERE database_id = ?",
                (database_id,),
            ).fetchone()

        total_q = int(queries["total"]) if queries else 0
        ok_q = int(queries["ok"]) if queries else 0
        return {
            "database_id": database_id,
            "by_status": {r["status"]: r["n"] for r in by_status},
            "by_kind": {r["kind"]: r["n"] for r in by_kind},
            "total_hypotheses": sum(r["n"] for r in by_status),
            "queries_run": total_q,
            "queries_succeeded": ok_q,
            "success_rate": round(ok_q / total_q, 4) if total_q else None,
            "exploration_count": db_row["exploration_count"] if db_row else 0,
            "last_explored_at": db_row["last_explored_at"] if db_row else None,
        }

    # -------------------------------------------------------------- query log

    def log_query(
        self,
        database_id: str,
        question: str,
        sql: str | None,
        succeeded: bool,
        *,
        attempts: int = 1,
        error: str | None = None,
        tables_used: Sequence[str] = (),
        trace: dict[str, Any] | None = None,
    ) -> int:
        with self._tx() as conn:
            cursor = conn.execute(
                """
                INSERT INTO query_log
                    (database_id, question, sql, succeeded, attempts, error,
                     tables_used, trace, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    database_id,
                    question,
                    sql,
                    1 if succeeded else 0,
                    attempts,
                    error,
                    json.dumps(list(tables_used)),
                    json.dumps(trace) if trace else None,
                    utcnow(),
                ),
            )
            return int(cursor.lastrowid)

    def recent_queries(self, database_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, question, sql, succeeded, attempts, error, tables_used,
                       created_at
                FROM query_log WHERE database_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (database_id, limit),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["succeeded"] = bool(item["succeeded"])
            item["tables_used"] = json.loads(item["tables_used"])
            out.append(item)
        return out


def _escape_like(text: str) -> str:
    """Escape LIKE wildcards so a name such as ``order_items`` matches literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ------------------------------------------------------------ deserialisation


def snapshot_from_dict(data: dict[str, Any]) -> SchemaSnapshot:
    """Rebuild a :class:`SchemaSnapshot` from its JSON form."""
    tables: list[TableProfile] = []
    for raw_table in data.get("tables", []):
        table = TableProfile(
            name=raw_table["name"],
            schema=raw_table.get("schema"),
            row_count=raw_table.get("row_count", 0),
            primary_key=list(raw_table.get("primary_key", [])),
            unique_constraints=[list(u) for u in raw_table.get("unique_constraints", [])],
            fingerprint=raw_table.get("fingerprint", ""),
            is_view=raw_table.get("is_view", False),
        )
        for raw_col in raw_table.get("columns", []):
            table.columns.append(
                ColumnProfile(
                    table=raw_col.get("table", table.name),
                    name=raw_col["name"],
                    data_type=raw_col.get("data_type", ""),
                    nullable=raw_col.get("nullable", True),
                    is_primary_key=raw_col.get("is_primary_key", False),
                    is_unique=raw_col.get("is_unique", False),
                    row_count=raw_col.get("row_count", 0),
                    null_count=raw_col.get("null_count", 0),
                    distinct_count=raw_col.get("distinct_count", 0),
                    distinct_is_exact=raw_col.get("distinct_is_exact", True),
                    min_value=raw_col.get("min_value"),
                    max_value=raw_col.get("max_value"),
                    example_values=list(raw_col.get("example_values", [])),
                )
            )
        tables.append(table)

    relationships = [
        Relationship(
            child_table=r["child_table"],
            child_column=r["child_column"],
            parent_table=r["parent_table"],
            parent_column=r["parent_column"],
            confidence=r["confidence"],
            sources=[EvidenceSource(s) for s in r.get("sources", [])],
            inclusion=r.get("inclusion"),
            parent_uniqueness=r.get("parent_uniqueness"),
            name_similarity=r.get("name_similarity"),
            sampled=r.get("sampled", False),
            notes=r.get("notes", ""),
            join_hint=r.get("join_hint", ""),
        )
        for r in data.get("relationships", [])
    ]

    return SchemaSnapshot(
        database_id=data["database_id"],
        dialect=data.get("dialect", "sqlite"),
        tables=tables,
        relationships=relationships,
        fingerprint=data.get("fingerprint", ""),
        explored_at=data.get("explored_at", utcnow()),
        duration_seconds=data.get("duration_seconds", 0.0),
    )
