"""Real-time schema drift listener for the demo.

Two modes, unified interface:

PostgreSQL
----------
ARGUS is read-only, so it never installs anything in the database. A database
administrator installs the ARGUS event triggers once per database
(``python -m argus drift-setup`` prints the SQL). They pg_notify
'argus_schema_drift' with the table each DDL command touched, and the core
:class:`argus.agents.drift_listener.SchemaChangeListener` LISTENs for that on
a read-only connection and hands each batch to ``on_ddl``, which re-explores
just those tables.

If the triggers are not installed, the demo falls back to polling the catalog.

SQLite
------
No DDL triggers exist at the SQL level. Instead a background thread re-runs
structural_snapshot() every SQLITE_POLL_SECS seconds and compares the
combined fingerprint. Because structural_snapshot() reads only the catalog
(never data rows) the poll is very cheap — typically < 5 ms on a small DB.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from argus.agents.drift_listener import (
    SchemaChange,
    SchemaChangeListener,
    is_postgres,
    missing_triggers,
)
from argus.db import Database

log = logging.getLogger("argus.demo.listener")

SQLITE_POLL_SECS = 3.0

BroadcastFn = Callable[[dict[str, Any]], None]
DdlFn = Callable[[list[SchemaChange] | None], None]


class DriftListener:
    """Watches a connected database for structural changes and broadcasts drift events."""

    def __init__(
        self,
        db: Database,
        check_fn: Callable[[], dict[str, Any]],
        on_ddl: DdlFn,
        broadcast: BroadcastFn,
    ) -> None:
        self.db          = db
        self._check      = check_fn   # poll mode: returns DriftReport.to_dict()
        self._on_ddl     = on_ddl     # trigger mode: handles one DDL batch
        self._broadcast  = broadcast
        self._stop_evt   = threading.Event()
        self._thread: threading.Thread | None = None
        self._pg: SchemaChangeListener | None = None
        self.mode: str = "inactive"

    # ---------------------------------------------------------------- public

    def start(self) -> None:
        if (self._thread and self._thread.is_alive()) or self._pg is not None:
            return
        self._stop_evt.clear()
        if is_postgres(self.db):
            self._start_postgres()
        else:
            self._start_poll(
                "sqlite_poll", f"Polling schema fingerprint every {SQLITE_POLL_SECS}s"
            )

    def stop(self) -> None:
        self._stop_evt.set()
        if self._pg is not None:
            self._pg.stop()
            self._pg = None

    # ---------------------------------------------------------------- postgres

    def _start_postgres(self) -> None:
        try:
            missing = missing_triggers(self.db)
        except Exception as err:
            log.warning("Could not check for the ARGUS event triggers (%s); polling instead", err)
            self._start_poll("pg_poll", "Could not check for event triggers — polling")
            return
        if missing:
            log.warning("ARGUS event triggers missing (%s); polling instead", ", ".join(missing))
            self._start_poll(
                "pg_poll",
                "Event triggers not installed (admin: python -m argus drift-setup) — polling",
            )
            return

        self.mode = "pg_trigger"
        self._pg = SchemaChangeListener(
            self.db.url, self._on_ddl, on_status=self._on_pg_status
        )
        self._pg.start()

    def _on_pg_status(self, state: str, message: str) -> None:
        self.mode = "pg_trigger" if state == "listening" else "pg_reconnecting"
        self._broadcast({"type": "monitor_start", "mode": self.mode, "message": message})

    # ---------------------------------------------------------------- polling

    def _start_poll(self, mode: str, message: str) -> None:
        self.mode = mode
        self._broadcast({"type": "monitor_start", "mode": mode, "message": message})
        self._thread = threading.Thread(target=self._run_poll, daemon=True)
        self._thread.start()

    def _run_poll(self, interval: float = SQLITE_POLL_SECS) -> None:
        while not self._stop_evt.is_set():
            try:
                # The check compares against the previous poll and advances its
                # own baseline, so its 'changed' flag is the whole answer: there
                # is no second notion of "last seen" here to fall out of step
                # with the diff the report carries.
                report = self._check()
                if report.get("changed"):
                    log.info("Schema change detected via poll: %s", report.get("summary"))
                    report["trigger"] = "poll_detected"
                    self._broadcast({"type": "drift_event", "report": report})
            except Exception as err:
                log.debug("Poll check error: %s", err)
            self._stop_evt.wait(timeout=interval)
