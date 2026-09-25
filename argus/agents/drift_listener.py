"""Push-based schema drift detection for PostgreSQL.

Checking the catalog before every question is cheap, but it is still a
catalog read per question, and it only notices a change when someone happens
to ask. On PostgreSQL the database can tell us instead: a pair of event
triggers (installed once by an administrator, see ``argus/sql``) send a
NOTIFY naming each table a DDL command touched, and this module LISTENs for
them on a dedicated connection.

ARGUS stays read-only throughout. LISTEN changes nothing in the database, the
listening session is itself put into read-only mode, and the only other query
here is a read of ``pg_event_trigger`` to confirm the triggers exist. When they
do not, or the connection drops, :attr:`SchemaChangeListener.healthy` goes
false and callers fall back to the per-question catalog check.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..db import Database

log = logging.getLogger("argus.drift_listener")

PG_NOTIFY_CHANNEL = "argus_schema_drift"
TRIGGER_NAMES = ("argus_ddl_end", "argus_sql_drop")

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
SETUP_SQL_PATH = SQL_DIR / "postgres_drift_triggers.sql"
UNINSTALL_SQL_PATH = SQL_DIR / "postgres_drift_triggers_uninstall.sql"


@dataclass(frozen=True)
class SchemaChange:
    """One table a DDL command touched, as reported by the event trigger.

    ``table`` is ``None`` when the trigger could not name it (DROP INDEX) or
    the payload was not understood; the receiver then re-reads the whole
    catalog.
    """

    event: str
    tag: str
    schema: str | None
    table: str | None

    @classmethod
    def from_payload(cls, payload: str) -> "SchemaChange":
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            data = None
        if not isinstance(data, dict):
            # A bare command tag, as the old demo trigger sent.
            return cls(event="unknown", tag=str(payload or "DDL"), schema=None, table=None)
        return cls(
            event=str(data.get("event") or "unknown"),
            tag=str(data.get("tag") or "DDL"),
            schema=data.get("schema") or None,
            table=data.get("table") or None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {"event": self.event, "tag": self.tag, "schema": self.schema, "table": self.table}


#: Receives a batch of changes, or ``None`` meaning "re-read everything".
ChangeFn = Callable[[list[SchemaChange] | None], None]
StatusFn = Callable[[str, str], None]


def is_postgres(database: Database) -> bool:
    return database.dialect.startswith("postgres")


def setup_sql() -> str:
    return SETUP_SQL_PATH.read_text(encoding="utf-8")


def uninstall_sql() -> str:
    return UNINSTALL_SQL_PATH.read_text(encoding="utf-8")


class TriggerCheckError(RuntimeError):
    """The catalog could not be read, so trigger presence is unknown."""


def missing_triggers(database: Database) -> list[str]:
    """Which ARGUS event triggers are absent or disabled. A catalog read only.

    Raises :class:`TriggerCheckError` when the check itself fails (the
    database is unreachable, say), so that is never mistaken for "not
    installed".
    """
    names = ", ".join(f"'{n}'" for n in TRIGGER_NAMES)
    result = database.execute(
        f"SELECT evtname FROM pg_event_trigger "
        f"WHERE evtname IN ({names}) AND evtenabled <> 'D'"
    )
    if not result.ok:
        raise TriggerCheckError(str(result.error).splitlines()[0])
    present = {str(row[0]) for row in result.rows}
    return [n for n in TRIGGER_NAMES if n not in present]


def libpq_dsn(url: str) -> str:
    """SQLAlchemy URL -> libpq URI (drops the ``+driver`` suffix)."""
    from sqlalchemy.engine import make_url

    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


class SchemaChangeListener:
    """LISTENs for the event triggers' notifications on a background thread.

    Notifications that arrive together (one migration touching several
    tables) are batched: after the first one, the listener keeps collecting
    for ``debounce`` seconds before handing the batch to ``on_change``.

    Each time the LISTEN connection is (re)established, ``on_change(None)``
    is called once, because DDL committed while nobody was listening sent
    notifications nobody received.
    """

    def __init__(
        self,
        url: str,
        on_change: ChangeFn,
        *,
        on_status: StatusFn | None = None,
        debounce: float = 0.3,
        reconnect_delay: float = 3.0,
    ) -> None:
        self.dsn = libpq_dsn(url)
        self._on_change = on_change
        self._on_status = on_status
        self.debounce = debounce
        self.reconnect_delay = reconnect_delay
        self._stop = threading.Event()
        self._listening = threading.Event()
        self._thread: threading.Thread | None = None
        self._conn: Any = None

    @property
    def healthy(self) -> bool:
        """True while a LISTEN connection is up; notifications will arrive."""
        return self._listening.is_set()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="argus-drift-listener", daemon=True
        )
        self._thread.start()

    def wait_until_listening(self, timeout: float = 5.0) -> bool:
        return self._listening.wait(timeout)

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        self._listening.clear()
        if self._thread and self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout)

    # ------------------------------------------------------------------ loop

    def _status(self, state: str, message: str) -> None:
        if self._on_status:
            try:
                self._on_status(state, message)
            except Exception:  # pragma: no cover - a UI hook must not kill the loop
                log.exception("Listener status callback failed")

    def _dispatch(self, changes: list[SchemaChange] | None) -> None:
        try:
            self._on_change(changes)
        except Exception:
            log.exception("Handling a schema change notification failed")

    def _run(self) -> None:
        import psycopg  # imported here: SQLite-only installs never need it

        while not self._stop.is_set():
            try:
                with psycopg.connect(self.dsn, autocommit=True) as conn:
                    # LISTEN is permitted in a read-only session; nothing on
                    # this connection can write.
                    conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
                    conn.execute(f"LISTEN {PG_NOTIFY_CHANNEL}")
                    self._listening.set()
                    log.info("Listening for DDL on channel '%s'", PG_NOTIFY_CHANNEL)
                    self._status("listening", "Live DDL listener active (LISTEN/NOTIFY)")
                    # Anything committed before LISTEN took effect was missed.
                    self._dispatch(None)
                    self._listen(conn)
            except Exception as err:
                if self._stop.is_set():
                    break
                log.warning(
                    "Drift listener connection lost (%s); retrying in %.0fs",
                    err, self.reconnect_delay,
                )
                self._status("disconnected", f"Listener disconnected: {type(err).__name__}")
            finally:
                self._listening.clear()
            self._stop.wait(self.reconnect_delay)

    def _listen(self, conn: Any) -> None:
        while not self._stop.is_set():
            batch = [
                SchemaChange.from_payload(n.payload)
                for n in conn.notifies(timeout=1.0, stop_after=1)
            ]
            if not batch:
                continue
            # Collect the rest of the same migration before acting.
            batch.extend(
                SchemaChange.from_payload(n.payload)
                for n in conn.notifies(timeout=self.debounce)
            )
            log.info(
                "DDL notification(s): %s",
                ", ".join(f"{c.tag} {c.table or '?'}" for c in batch),
            )
            self._dispatch(batch)
