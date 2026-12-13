"""Database connectivity, read-only enforcement, and safe query execution.

ARGUS is a retrieval-only system: it must never be able to modify the database
it is exploring. Safety is enforced at three independent layers.

1. Connection layer  - SQLite is opened with the ``mode=ro`` URI flag, and
   PostgreSQL sessions are put into ``READ ONLY`` transactions.
2. Parser layer      - every statement is parsed with sqlglot and rejected
   unless it is a single SELECT (or a WITH ... SELECT).
3. Execution layer   - a row cap and a wall-clock timeout bound every query.

Supporting both SQLite and PostgreSQL matters because the BIRD and Spider
benchmarks ship as SQLite files while the project targets PostgreSQL in
deployment. SQLAlchemy gives one introspection API across both.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Sequence
from urllib.parse import quote

import sqlglot
from sqlglot import expressions as exp
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

from .values import (
    SQLITE_NORMALIZE_FUNCTION,
    SQLITE_SAMPLE_KEY_FUNCTION,
    normalize_value,
    sample_key,
)


class UnsafeQueryError(Exception):
    """Raised when a statement is not a single read-only SELECT."""


class QueryTimeoutError(Exception):
    """Raised when a query exceeds the configured wall-clock budget."""


# Statement types that are unconditionally rejected. Anything that is not an
# explicit SELECT/WITH is rejected anyway; this list produces better messages.
_FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.TruncateTable,
    exp.Grant,
    exp.Command,  # catches VACUUM, ATTACH, PRAGMA, CALL, and friends
)

# Dialect names understood by sqlglot, keyed by SQLAlchemy dialect name.
_SQLGLOT_DIALECTS = {
    "sqlite": "sqlite",
    "postgresql": "postgres",
    "postgres": "postgres",
    "mysql": "mysql",
    "duckdb": "duckdb",
}


def sqlglot_dialect(sa_dialect: str) -> str | None:
    return _SQLGLOT_DIALECTS.get(sa_dialect.lower())


def assert_read_only(sql: str, dialect: str = "sqlite") -> exp.Expression:
    """Parse ``sql`` and raise :class:`UnsafeQueryError` unless it is a SELECT.

    Returns the parsed expression so callers can reuse it.
    """
    if not sql or not sql.strip():
        raise UnsafeQueryError("Empty statement.")

    glot = sqlglot_dialect(dialect)
    try:
        statements = [s for s in sqlglot.parse(sql, read=glot) if s is not None]
    except Exception as err:  # sqlglot raises several parse error types
        raise UnsafeQueryError(f"Could not parse SQL: {err}") from err

    if len(statements) == 0:
        raise UnsafeQueryError("Empty statement.")
    if len(statements) > 1:
        raise UnsafeQueryError(
            "Multiple statements are not allowed; submit a single SELECT."
        )

    stmt = statements[0]

    for node in stmt.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise UnsafeQueryError(
                f"Statement contains a non-read-only operation "
                f"({type(node).__name__.upper()}). ARGUS is retrieval-only."
            )

    if not isinstance(stmt, (exp.Select, exp.Union, exp.Except, exp.Intersect, exp.Subquery)):
        raise UnsafeQueryError(
            f"Only SELECT statements are permitted, got {type(stmt).__name__.upper()}."
        )

    return stmt


def apply_row_limit(sql: str, limit: int, dialect: str = "sqlite") -> str:
    """Return ``sql`` with a LIMIT no larger than ``limit``.

    An existing smaller LIMIT is preserved. Falls back to the original SQL if
    the statement cannot be rewritten (a UNION, for instance), in which case
    the execution layer truncates the cursor instead.
    """
    glot = sqlglot_dialect(dialect)
    try:
        stmt = sqlglot.parse_one(sql, read=glot)
    except Exception:
        return sql

    if not isinstance(stmt, exp.Select):
        return sql

    existing = stmt.args.get("limit")
    if existing is not None:
        try:
            current = int(existing.expression.name)
            if current <= limit:
                return sql
        except (AttributeError, TypeError, ValueError):
            pass

    try:
        return stmt.limit(limit).sql(dialect=glot)
    except Exception:
        return sql


@dataclass
class QueryResult:
    """The outcome of executing one statement."""

    sql: str
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    duration_seconds: float = 0.0
    error: str | None = None
    error_type: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "sql": self.sql,
            "columns": self.columns,
            "rows": self.rows,
            "row_count": self.row_count,
            "truncated": self.truncated,
            "duration_seconds": round(self.duration_seconds, 4),
            "ok": self.ok,
            "error": self.error,
            "error_type": self.error_type,
        }


def build_url(target: str) -> str:
    """Turn a user-supplied target into a SQLAlchemy URL.

    Accepts a filesystem path to a ``.sqlite``/``.db`` file (as shipped by
    BIRD and Spider) or a full SQLAlchemy/libpq URL.
    """
    target = target.strip()
    if not target:
        raise ValueError("No database target supplied.")

    if "://" in target:
        # Normalise the bare libpq scheme SQLAlchemy does not accept.
        if target.startswith("postgres://"):
            target = "postgresql://" + target[len("postgres://") :]
        return target

    path = Path(target).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"No such database file: {path}")
    return sqlite_readonly_url(path)


def sqlite_readonly_url(path: Path | str) -> str:
    """Build a SQLAlchemy URL that opens a SQLite file read-only."""
    resolved = Path(path).expanduser().resolve()
    # The URI form requires a percent-encoded absolute path.
    encoded = quote(str(resolved))
    return f"sqlite:///file:{encoded}?mode=ro&uri=true"


def database_id_for(url: str) -> str:
    """A stable, human-readable identifier for a database target."""
    if url.startswith("sqlite:"):
        match = re.search(r"file:([^?]+)", url)
        if match:
            from urllib.parse import unquote

            return Path(unquote(match.group(1))).stem
        match = re.search(r"sqlite:///(.+)", url)
        if match:
            return Path(match.group(1)).stem
        return "sqlite"

    try:
        from sqlalchemy.engine import make_url

        parsed = make_url(url)
        host = parsed.host or "local"
        name = parsed.database or "postgres"
        return f"{host}:{name}"
    except Exception:
        return re.sub(r"[^A-Za-z0-9_.:-]+", "_", url)[:64]


class Database:
    """A read-only handle on one database, plus safe execution helpers."""

    def __init__(self, target: str, *, query_timeout: float = 30.0) -> None:
        self.url = build_url(target)
        self.query_timeout = query_timeout
        self.engine: Engine = self._make_engine(self.url)
        self.dialect = self.engine.dialect.name
        self.database_id = database_id_for(self.url)

    # ------------------------------------------------------------------ setup

    @staticmethod
    def _make_engine(url: str) -> Engine:
        if url.startswith("sqlite:"):
            engine = create_engine(
                url,
                future=True,
                connect_args={"check_same_thread": False},
                poolclass=None,
            )

            @event.listens_for(engine, "connect")
            def _configure_sqlite(dbapi_conn, _record):  # pragma: no cover - hook
                # Benchmark databases (Spider especially) contain byte
                # sequences that are not valid UTF-8. Without this the driver
                # raises on perfectly ordinary SELECTs.
                dbapi_conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
                # The explorer's in-database inclusion checks compare values
                # through the same normalisation as its in-memory path.
                dbapi_conn.create_function(
                    SQLITE_NORMALIZE_FUNCTION, 1, normalize_value, deterministic=True
                )
                # ...and draw their samples in the same fixed pseudo-random order.
                dbapi_conn.create_function(
                    SQLITE_SAMPLE_KEY_FUNCTION, 1, sample_key, deterministic=True
                )

            return engine

        engine = create_engine(url, future=True, pool_pre_ping=True)

        if engine.dialect.name.startswith("postgres"):

            @event.listens_for(engine, "connect")
            def _configure_postgres(dbapi_conn, _record):  # pragma: no cover - hook
                cur = dbapi_conn.cursor()
                try:
                    cur.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
                finally:
                    cur.close()

        return engine

    # -------------------------------------------------------------- execution

    @contextmanager
    def connect(self) -> Iterator[Any]:
        conn = self.engine.connect()
        try:
            yield conn
        finally:
            conn.close()

    def _install_timeout(self, conn, seconds: float) -> Any:
        """Arm a wall-clock abort for the current statement.

        SQLite gets a progress handler that aborts once the budget is spent;
        PostgreSQL gets a server-side ``statement_timeout``. Returns a callable
        that removes the guard, or ``None``.
        """
        raw = conn.connection.driver_connection

        if self.dialect == "sqlite" and isinstance(raw, sqlite3.Connection):
            deadline = time.monotonic() + seconds

            def _handler() -> int:
                return 1 if time.monotonic() > deadline else 0

            # Called every N virtual-machine instructions.
            raw.set_progress_handler(_handler, 10_000)
            return lambda: raw.set_progress_handler(None, 0)

        if self.dialect.startswith("postgres"):
            millis = max(1, int(seconds * 1000))
            conn.exec_driver_sql(f"SET LOCAL statement_timeout = {millis}")
            return None

        return None

    def execute(
        self,
        sql: str,
        *,
        params: Sequence[Any] | dict[str, Any] | None = None,
        row_limit: int | None = None,
        timeout: float | None = None,
        enforce_read_only: bool = True,
        deterministic: bool = False,
    ) -> QueryResult:
        """Run ``sql`` and return a :class:`QueryResult`, never raising on
        database errors -- they are captured so the self-correction loop can
        read them.

        ``deterministic=True`` is for the explorer's sampling queries, whose
        ``LIMIT`` without ``ORDER BY`` must return the same rows every run.
        On PostgreSQL it turns off synchronized sequential scans (which start
        a scan wherever a concurrent one happens to be) and parallel workers
        (which interleave rows in arbitrary order) for that statement only,
        so the scan reads the table from its first block on every run.
        """
        timeout = self.query_timeout if timeout is None else timeout
        result = QueryResult(sql=sql)

        if enforce_read_only:
            try:
                assert_read_only(sql, self.dialect)
            except UnsafeQueryError as err:
                result.error = str(err)
                result.error_type = "UnsafeQueryError"
                return result

        started = time.monotonic()
        release = None
        try:
            with self.engine.connect() as conn:
                # An explicit read-only transaction on PostgreSQL; harmless
                # elsewhere because SQLite is already opened mode=ro.
                if self.dialect.startswith("postgres"):
                    conn.exec_driver_sql("BEGIN READ ONLY")
                    if deterministic:
                        conn.exec_driver_sql("SET LOCAL synchronize_seqscans = off")
                        conn.exec_driver_sql("SET LOCAL max_parallel_workers_per_gather = 0")

                release = self._install_timeout(conn, timeout)
                cursor = conn.execute(text(sql), params or {})

                if cursor.returns_rows:
                    result.columns = list(cursor.keys())
                    if row_limit is not None:
                        rows = cursor.fetchmany(row_limit + 1)
                        if len(rows) > row_limit:
                            result.truncated = True
                            rows = rows[:row_limit]
                    else:
                        rows = cursor.fetchall()
                    result.rows = [list(r) for r in rows]
                    result.row_count = len(result.rows)
        except Exception as err:
            message = str(err)
            if "interrupted" in message.lower() or "statement timeout" in message.lower():
                result.error = f"Query exceeded the {timeout:g}s time budget."
                result.error_type = "QueryTimeoutError"
            else:
                result.error = message
                result.error_type = type(err).__name__
        finally:
            if release is not None:
                try:
                    release()
                except Exception:
                    pass
            result.duration_seconds = time.monotonic() - started

        return result

    def scalar(self, sql: str, default: Any = None, *, timeout: float | None = None) -> Any:
        """Convenience for single-value probes used by the explorer."""
        res = self.execute(sql, row_limit=1, timeout=timeout)
        if not res.ok or not res.rows or not res.rows[0]:
            return default
        return res.rows[0][0]

    def dispose(self) -> None:
        self.engine.dispose()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Database {self.database_id} ({self.dialect})>"


def quote_identifier(name: str, dialect: str = "sqlite") -> str:
    """Quote an identifier for interpolation into generated probe SQL."""
    if dialect.startswith("mysql"):
        return "`" + name.replace("`", "``") + "`"
    return '"' + name.replace('"', '""') + '"'
