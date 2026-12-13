"""Demo backend — three modules only: Explore, Schema Graph, Drift.

Accepts any SQLite path or PostgreSQL/SQLAlchemy URL at connect time.
No LLM required. No full orchestrator. Just the three deterministic modules.
"""

from __future__ import annotations

import asyncio
import json
import queue
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from argus.agents.drift import (
    Baseline,
    DriftDetector,
    apply_schema_changes,
    baseline_from,
    structural_snapshot,
    touched_tables,
)
from argus.agents.drift_listener import SchemaChange
from argus.agents.explorer import Explorer, catalog_schema
from argus.agents.memory import Memory
from argus.agents.schema_graph import SchemaGraph
from argus.config import get_settings
from argus.db import Database
from listener import DriftListener

STATIC_DIR = Path(__file__).parent / "static"
MEMORY_DB  = Path(__file__).parent / "demo_memory.sqlite"

app = FastAPI(title="ARGUS Demo", version="0.3.0")

# ------------------------------------------------------------------ state


class _State:
    def __init__(self) -> None:
        self.lock    = threading.RLock()
        # Serialises schema refreshes (DDL notifications) without holding
        # `lock`, which the UI's status polling also needs.
        self.refresh_lock = threading.Lock()
        self.db: Database | None           = None
        self.memory  = Memory(MEMORY_DB)
        self.snapshot = None
        self.graph: SchemaGraph | None     = None
        self.current_url: str | None       = None
        self.listener: DriftListener | None = None
        # What the drift poller last observed. Held here, not in memory, so a
        # concurrent re-exploration cannot move it out from under the poller.
        self.poll_baseline: Baseline | None = None
        # SSE: each connected client gets a thread-safe queue
        self._sse_clients: list[queue.SimpleQueue] = []
        self.job: dict[str, Any] = {
            "running": False, "message": "Not connected",
            "fraction": 0.0, "error": None,
        }

    def set_progress(self, msg: str, frac: float) -> None:
        with self.lock:
            self.job["message"] = msg
            self.job["fraction"] = round(min(1.0, max(0.0, frac)), 3)

    def broadcast(self, event: dict[str, Any]) -> None:
        """Push an event to every connected SSE client (thread-safe)."""
        with self.lock:
            clients = list(self._sse_clients)
        for q in clients:
            try:
                q.put_nowait(event)
            except Exception:
                pass

    def add_sse_client(self, q: "queue.SimpleQueue") -> None:
        with self.lock:
            self._sse_clients.append(q)

    def remove_sse_client(self, q: "queue.SimpleQueue") -> None:
        with self.lock:
            try:
                self._sse_clients.remove(q)
            except ValueError:
                pass


state = _State()

# ------------------------------------------------------------------ helpers


def _resolve_url(target: str) -> str:
    """Turn a bare file path into a sqlite:/// URL; pass through full URLs."""
    t = target.strip()
    if "://" in t:
        return t
    # treat as a filesystem path
    p = Path(t)
    if not p.is_absolute():
        p = Path.cwd() / p
    return f"sqlite:///{p}"


def _jsonable(value: Any) -> Any:
    import datetime, decimal
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<{len(bytes(value))} bytes>"
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (datetime.date, datetime.datetime, datetime.time)):
        return value.isoformat()
    return value


def _require_graph() -> SchemaGraph:
    if state.graph is None:
        raise HTTPException(409, "Not connected. Run /api/connect first.")
    return state.graph


def _require_snapshot():
    if state.snapshot is None:
        raise HTTPException(409, "Not connected. Run /api/connect first.")
    return state.snapshot


# ------------------------------------------------------------------ routes


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def status() -> dict[str, Any]:
    with state.lock:
        job = dict(state.job)
    snap = state.snapshot
    return {
        "connected":    snap is not None,
        "current_url":  state.current_url,
        "table_count":  len(snap.tables) if snap else 0,
        "rel_count":    len(snap.relationships) if snap else 0,
        "job":          job,
        "known_databases": state.memory.known_databases(),
    }


@app.get("/api/progress")
def progress() -> dict[str, Any]:
    with state.lock:
        return dict(state.job)


class ConnectRequest(BaseModel):
    target: str        # SQLite path or full DB URL
    force: bool = False


@app.post("/api/connect")
def connect(req: ConnectRequest) -> dict[str, Any]:
    with state.lock:
        if state.job["running"]:
            raise HTTPException(409, "Already running.")
        state.job.update({
            "running": True, "message": "Connecting…",
            "fraction": 0.0, "error": None,
        })

    def worker() -> None:
        try:
            url = _resolve_url(req.target)
            db  = Database(url)
            settings = get_settings()
            memory   = state.memory

            existing = memory.load_snapshot(db.database_id)
            if existing and not req.force:
                state.set_progress("Loading from memory…", 0.3)
                # DDL committed while the demo was not running reached no
                # listener: diff the catalog (no row reads) and re-explore
                # only the tables that moved.
                state.set_progress("Checking memory against the catalog…", 0.4)
                report, refreshed = apply_schema_changes(
                    db, memory, existing, None, settings=settings.exploration
                )
                snapshot = refreshed or existing
                if refreshed is not None:
                    state.set_progress(report.summary + " Changed tables re-explored.", 0.8)
            else:
                state.set_progress("Cataloguing tables…", 0.1)
                explorer = Explorer(db, settings=settings.exploration)
                snapshot = explorer.explore(progress=state.set_progress)
                memory.save_snapshot(snapshot)

            graph = SchemaGraph(snapshot)

            # Record hypotheses into persistent memory (FK, PK beliefs etc.)
            state.set_progress("Recording hypotheses…", 0.92)
            memory.record_snapshot_hypotheses(snapshot)

            with state.lock:
                state.db          = db
                state.snapshot    = snapshot
                state.graph       = graph
                state.current_url = req.target
                state.job.update({
                    "running": False, "message": "Ready", "fraction": 1.0,
                })

            # Stop any previous listener, start a new one
            _restart_listener(db)
        except Exception as err:
            import traceback; traceback.print_exc()
            with state.lock:
                state.job.update({
                    "running": False, "message": "Failed",
                    "fraction": 0.0, "error": f"{type(err).__name__}: {err}",
                })

    threading.Thread(target=worker, daemon=True).start()
    return {"started": True}


@app.get("/api/schema")
def schema() -> dict[str, Any]:
    snap = _require_snapshot()
    return _jsonable(snap.to_dict())


@app.get("/api/graph")
def graph() -> dict[str, Any]:
    g = _require_graph()
    return _jsonable(g.to_dict())


@app.get("/api/table/{name}")
def table_detail(name: str) -> dict[str, Any]:
    snap = _require_snapshot()
    tbl  = snap.table(name)
    if tbl is None:
        raise HTTPException(404, f"Table '{name}' not found.")
    g    = state.graph
    rels = g.relationships_for(name) if g else []
    return _jsonable({
        "table":         tbl.to_dict(),
        "relationships": [r.to_dict() for r in rels],
        "neighbours":    [n.table for n in (g.neighbours(name) if g else [])],
    })


@app.get("/api/memory")
def memory_report() -> dict[str, Any]:
    snap = _require_snapshot()
    db_id = snap.database_id
    mem   = state.memory
    stats = mem.stats(db_id)
    hyps  = mem.hypotheses(db_id, limit=200)
    return _jsonable({
        "stats": stats,
        "hypotheses": [h.to_dict() for h in hyps],
    })


@app.get("/api/graph/analytics")
def graph_analytics() -> dict[str, Any]:
    g = _require_graph()
    # Degree distribution for top tables
    top = sorted(
        [{"table": n, "degree": g.graph.degree(n), "row_count": (g.table(n).row_count if g.table(n) else 0)}
         for n in g.tables],
        key=lambda x: -x["degree"],
    )[:10]
    return _jsonable({
        "components": g.components(),
        "orphans":    g.orphan_tables(),
        "top_connected": top,
        "component_count": len(g.components()),
        "orphan_count":    len(g.orphan_tables()),
    })


class PathRequest(BaseModel):
    source: str
    target: str


@app.post("/api/graph/path")
def join_path(req: PathRequest) -> dict[str, Any]:
    g = _require_graph()
    path = g.join_path(req.source, req.target)
    if path is None:
        return {"found": False, "source": req.source, "target": req.target}
    return _jsonable({"found": True, **path.to_dict()})


@app.get("/api/drift")
def drift() -> dict[str, Any]:
    db = state.db
    if db is None:
        raise HTTPException(409, "Not connected.")
    report = DriftDetector(db, state.memory).check(invalidate=False)
    return _jsonable(report.to_dict())


@app.post("/api/simulate-drift")
def simulate_drift() -> dict[str, Any]:
    """Apply additive structural changes to a SQLite demo database."""
    if state.db is None:
        raise HTTPException(409, "Not connected.")
    url = state.current_url or ""
    if "sqlite" not in url.lower() and "://" not in url:
        raise HTTPException(400, "Drift simulation only works on SQLite databases.")

    # Extract the file path from the URL
    if url.startswith("sqlite:///"):
        db_path = url[len("sqlite:///"):]
    else:
        db_path = url  # bare path

    conn = sqlite3.connect(db_path)
    changes: list[str] = []
    try:
        try:
            conn.execute("ALTER TABLE passengers ADD COLUMN phone_number TEXT")
            changes.append("Added column: passengers.phone_number")
        except sqlite3.OperationalError:
            pass

        conn.execute("""
            CREATE TABLE IF NOT EXISTS incident_reports (
                report_id   INTEGER PRIMARY KEY,
                flight_id   INTEGER REFERENCES flights(flight_id),
                reported_at TEXT NOT NULL,
                severity    TEXT NOT NULL DEFAULT 'low',
                description TEXT
            )
        """)
        changes.append("Added table: incident_reports")

        try:
            conn.execute("ALTER TABLE bookings ADD COLUMN status_code INTEGER")
            changes.append("Added column: bookings.status_code")
        except sqlite3.OperationalError:
            pass

        conn.commit()
    finally:
        conn.close()

    # Dispose engine so next catalog read sees the fresh schema
    try:
        state.db.engine.dispose()
    except Exception:
        pass
    new_url = _resolve_url(state.current_url)
    state.db = Database(new_url)

    # Re-explore in background so the explorer shows updated schema (incl. 0-row tables)
    def _re_explore() -> None:
        try:
            db = Database(new_url)
            settings = get_settings()
            explorer = Explorer(db, settings=settings.exploration)
            snapshot = explorer.explore()
            state.memory.save_snapshot(snapshot)
            state.memory.record_snapshot_hypotheses(snapshot)
            graph = SchemaGraph(snapshot)
            with state.lock:
                state.db      = db
                state.snapshot = snapshot
                state.graph   = graph
            state.broadcast({"type": "schema_refresh", "message": "Schema updated after drift"})
        except Exception as err:
            import traceback; traceback.print_exc()

    threading.Thread(target=_re_explore, daemon=True).start()

    return {"applied": changes}


def _drift_check_fn() -> dict[str, Any]:
    """Callable passed to the listener — runs a drift check and returns the report dict.

    The comparison is against the previous *poll*, not against what memory last
    recorded. Memory's baseline jumps forward whenever a snapshot is saved (the
    re-exploration after a simulated change does exactly that), and a poll landing
    after such a save would diff the schema against itself — reporting a dropped
    table as "no structural change".
    """
    db = state.db
    if db is None:
        return {}
    with state.lock:
        baseline = state.poll_baseline
    current = structural_snapshot(db)
    report = DriftDetector(db, state.memory).check(
        invalidate=True, baseline=baseline, current_tables=current
    )
    with state.lock:
        state.poll_baseline = baseline_from(current)
    return _jsonable(report.to_dict())


def _handle_ddl(changes: list[SchemaChange] | None) -> None:
    """PostgreSQL trigger mode: re-explore just the tables a DDL batch touched.

    ``changes`` is ``None`` when the listener (re)connects: DDL committed while
    nobody was listening is caught by diffing every table's structure.
    """
    db, snap = state.db, state.snapshot
    if db is None or snap is None:
        return

    for change in changes or []:
        where = f"{change.schema}.{change.table}" if change.table else "(unnamed object)"
        state.broadcast({
            "type": "ddl_notify",
            "change": change.to_dict(),
            "message": f"NOTIFY: {change.tag} on {where}",
        })

    schema = catalog_schema(db)
    if changes is None or any(c.table is None for c in changes):
        tables = None
    else:
        tables = {f"{c.schema}.{c.table}" for c in changes if c.schema == schema}
        if not tables:
            return

    with state.refresh_lock:
        report, refreshed = apply_schema_changes(
            db, state.memory, state.snapshot or snap, tables,
            settings=get_settings().exploration,
        )
        if refreshed is not None:
            graph = SchemaGraph(refreshed)
            with state.lock:
                state.snapshot = refreshed
                state.graph    = graph

    if changes is None and not report.changed:
        return  # a quiet reconnect: nothing was missed

    payload = _jsonable(report.to_dict())
    payload["trigger"] = (
        ", ".join(sorted({c.tag for c in changes})) if changes else "listener reconnect"
    )
    state.broadcast({"type": "drift_event", "report": payload})
    if refreshed is not None:
        state.broadcast({
            "type": "schema_refresh",
            "message": (
                "Re-explored only "
                + ", ".join(sorted(touched_tables(report)))
                + f" in {refreshed.duration_seconds:.2f}s; other tables kept from memory"
            ),
        })


def _restart_listener(db: Database) -> None:
    if state.listener:
        try:
            state.listener.stop()
        except Exception:
            pass
    # A new connection starts from a clean slate: the first poll establishes
    # the baseline rather than reporting the whole schema as drift.
    with state.lock:
        state.poll_baseline = None
    listener = DriftListener(
        db=db,
        check_fn=_drift_check_fn,
        on_ddl=_handle_ddl,
        broadcast=state.broadcast,
    )
    state.listener = listener
    listener.start()


@app.get("/api/events")
async def sse_events():
    """Server-Sent Events stream — pushes drift events and monitor status to the UI."""
    q: queue.SimpleQueue = queue.SimpleQueue()
    state.add_sse_client(q)

    async def generate():
        last_ping = asyncio.get_event_loop().time()
        try:
            # Send current monitor status immediately on connect
            if state.listener:
                yield f"data: {json.dumps({'type': 'monitor_status', 'mode': state.listener.mode})}\n\n"
            while True:
                try:
                    event = q.get_nowait()
                    yield f"data: {json.dumps(event)}\n\n"
                except queue.Empty:
                    await asyncio.sleep(0.2)
                    now = asyncio.get_event_loop().time()
                    if now - last_ping > 15:
                        yield ": keepalive\n\n"
                        last_ping = now
        except asyncio.CancelledError:
            pass
        finally:
            state.remove_sse_client(q)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=7860, reload=False)
