"""Real-time schema drift listener.

Two modes, unified interface:

PostgreSQL
----------
1. Installs an event trigger (requires superuser; falls back to polling if not
   allowed) that fires pg_notify('argus_schema_drift', <ddl tag>) on every
   DDL command that completes.
2. A background thread opens a dedicated psycopg connection, issues LISTEN,
   and blocks on conn.notifies(). On any notification it runs DriftDetector
   and broadcasts the result to every connected SSE client.

SQLite
------
No DDL triggers exist at the SQL level. Instead a background thread re-runs
structural_snapshot() every SQLITE_POLL_SECS seconds and compares the
combined fingerprint. Because structural_snapshot() reads only the catalog
(never data rows) the poll is very cheap — typically < 5 ms on a small DB.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable

log = logging.getLogger("argus.demo.listener")

SQLITE_POLL_SECS = 3.0
PG_NOTIFY_CHANNEL = "argus_schema_drift"

_PG_TRIGGER_SQL = """
CREATE OR REPLACE FUNCTION argus_notify_ddl()
RETURNS event_trigger LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('{channel}', TG_TAG);
END;
$$;
""".format(channel=PG_NOTIFY_CHANNEL)

_PG_EVENT_TRIGGER_SQL = """
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_event_trigger WHERE evtname = 'argus_ddl_watcher'
  ) THEN
    CREATE EVENT TRIGGER argus_ddl_watcher
      ON ddl_command_end
      EXECUTE FUNCTION argus_notify_ddl();
  END IF;
END;
$$;
"""

_PG_DROP_TRIGGER_SQL = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_event_trigger WHERE evtname = 'argus_ddl_watcher') THEN
    DROP EVENT TRIGGER argus_ddl_watcher;
  END IF;
END;
$$;
DROP FUNCTION IF EXISTS argus_notify_ddl();
"""


BroadcastFn = Callable[[dict[str, Any]], None]


class DriftListener:
    """Watches a connected database for structural changes and broadcasts drift events."""

    def __init__(
        self,
        db_url: str,
        database_id: str,
        check_fn: Callable[[], dict[str, Any]],
        broadcast: BroadcastFn,
    ) -> None:
        self.db_url      = db_url
        self.database_id = database_id
        self._check      = check_fn   # returns DriftReport.to_dict()
        self._broadcast  = broadcast
        self._stop_evt   = threading.Event()
        self._thread: threading.Thread | None = None
        self.mode: str = "inactive"
        self.pg_trigger_installed = False

    # ---------------------------------------------------------------- public

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_evt.clear()
        is_pg = "postgresql" in self.db_url or "postgres" in self.db_url
        if is_pg:
            self._thread = threading.Thread(target=self._run_postgres, daemon=True)
        else:
            self._thread = threading.Thread(target=self._run_sqlite_poll, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self.pg_trigger_installed:
            self._cleanup_pg_trigger()

    # ---------------------------------------------------------------- postgres

    def _run_postgres(self) -> None:
        try:
            import psycopg  # type: ignore[import-untyped]
        except ImportError:
            log.warning("psycopg not available — falling back to polling for PostgreSQL")
            self._run_generic_poll()
            return

        # Try to install the event trigger (needs superuser / CREATE privilege)
        dsn = self._pg_dsn()
        try:
            with psycopg.connect(dsn, autocommit=True) as setup_conn:
                setup_conn.execute(_PG_TRIGGER_SQL)
                setup_conn.execute(_PG_EVENT_TRIGGER_SQL)
            self.pg_trigger_installed = True
            self.mode = "pg_trigger"
            log.info("PostgreSQL event trigger installed — using LISTEN/NOTIFY")
            self._broadcast({"type": "monitor_start", "mode": "pg_trigger",
                             "message": "Live DDL trigger active (LISTEN/NOTIFY)"})
            self._listen_loop(psycopg, dsn)
        except Exception as err:
            log.warning("Could not install event trigger (%s) — falling back to polling", err)
            self._broadcast({"type": "monitor_start", "mode": "pg_poll",
                             "message": f"Polling mode (trigger install failed: {type(err).__name__})"})
            self.mode = "pg_poll"
            self._run_generic_poll()

    def _listen_loop(self, psycopg: Any, dsn: str) -> None:
        while not self._stop_evt.is_set():
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    conn.execute(f"LISTEN {PG_NOTIFY_CHANNEL}")
                    log.info("Listening on channel '%s'", PG_NOTIFY_CHANNEL)
                    for notify in conn.notifies(timeout=5.0):
                        if self._stop_evt.is_set():
                            break
                        ddl_tag = notify.payload or "DDL"
                        log.info("DDL notification received: %s", ddl_tag)
                        self._run_check(trigger=ddl_tag)
            except Exception as err:
                if not self._stop_evt.is_set():
                    log.warning("LISTEN connection lost (%s), reconnecting in 3s", err)
                    time.sleep(3)

    def _cleanup_pg_trigger(self) -> None:
        try:
            import psycopg  # type: ignore[import-untyped]
            with psycopg.connect(self._pg_dsn(), autocommit=True) as conn:
                for stmt in _PG_DROP_TRIGGER_SQL.strip().split(";"):
                    s = stmt.strip()
                    if s:
                        conn.execute(s)
            log.info("Removed PostgreSQL event trigger")
        except Exception as err:
            log.debug("Could not clean up trigger: %s", err)

    def _pg_dsn(self) -> str:
        """Return a writable (non-read-only) DSN for trigger installation."""
        return self.db_url

    # ---------------------------------------------------------------- sqlite / fallback polling

    def _run_sqlite_poll(self) -> None:
        self.mode = "sqlite_poll"
        self._broadcast({"type": "monitor_start", "mode": "sqlite_poll",
                         "message": f"Polling schema fingerprint every {SQLITE_POLL_SECS}s"})
        self._run_generic_poll(interval=SQLITE_POLL_SECS)

    def _run_generic_poll(self, interval: float = SQLITE_POLL_SECS) -> None:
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

    # ---------------------------------------------------------------- shared

    def _run_check(self, trigger: str = "unknown") -> None:
        try:
            report = self._check()
            report["trigger"] = trigger
            self._broadcast({"type": "drift_event", "report": report})
        except Exception as err:
            log.warning("Drift check after trigger failed: %s", err)
