"""FastAPI backend for the ARGUS web interface.

A single active :class:`Orchestrator` is held per server process, which suits
the intended single-analyst use. Exploration runs on a background thread and
reports progress through ``/api/progress`` so the UI can show what the
deterministic agents are doing instead of freezing on a long request.
"""

from __future__ import annotations

import logging
import threading
import traceback
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..agents.drift import DriftDetector
from ..agents.llm import LLMUnavailableError
from ..agents.memory import Memory
from ..config import get_settings
from ..orchestrator import Orchestrator

log = logging.getLogger("argus.web")

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="ARGUS", version="1.0.0")


# --------------------------------------------------------------- session state


class Session:
    """Holds the one active orchestrator and the state of any running job."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.orchestrator: Orchestrator | None = None
        self.memory = Memory(get_settings().memory_path)
        self.job: dict[str, Any] = {
            "running": False,
            "message": "Idle",
            "fraction": 0.0,
            "error": None,
            "result": None,
        }

    def require(self) -> Orchestrator:
        if self.orchestrator is None or not self.orchestrator.ready:
            raise HTTPException(
                status_code=409,
                detail="No database is connected. Connect to one first.",
            )
        return self.orchestrator

    def set_progress(self, message: str, fraction: float) -> None:
        with self.lock:
            self.job["message"] = message
            self.job["fraction"] = round(min(1.0, max(0.0, fraction)), 4)


session = Session()


# ------------------------------------------------------------------- schemas


class ConnectRequest(BaseModel):
    target: str = Field(
        ...,
        description="Path to a .sqlite file, or a SQLAlchemy/PostgreSQL URL.",
    )
    force_explore: bool = Field(
        False, description="Re-explore even if schema knowledge already exists."
    )


class AskRequest(BaseModel):
    question: str
    max_tables: int = Field(8, ge=1, le=40)
    hint: str = ""


class SQLRequest(BaseModel):
    sql: str


# --------------------------------------------------------------------- routes


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/status")
def status() -> dict[str, Any]:
    with session.lock:
        job = dict(session.job)
    orchestrator = session.orchestrator
    settings = get_settings()
    return {
        "connected": bool(orchestrator and orchestrator.ready),
        "database_id": orchestrator.database_id if orchestrator else None,
        "dialect": orchestrator.db.dialect if orchestrator else None,
        "llm_available": bool(getattr(orchestrator.llm, "available", False))
        if orchestrator
        else bool(settings.llm.configured),
        "llm_model": settings.llm.model,
        "drift_mode": orchestrator.drift_status if orchestrator else None,
        "job": job,
        "known_databases": session.memory.known_databases(),
    }


@app.get("/api/progress")
def progress() -> dict[str, Any]:
    with session.lock:
        return dict(session.job)


@app.post("/api/connect")
def connect(request: ConnectRequest) -> dict[str, Any]:
    """Start connecting and exploring on a background thread."""
    with session.lock:
        if session.job["running"]:
            raise HTTPException(status_code=409, detail="A job is already running.")
        session.job.update(
            {"running": True, "message": "Connecting", "fraction": 0.0,
             "error": None, "result": None}
        )

    def worker() -> None:
        try:
            orchestrator = Orchestrator(
                request.target, settings=get_settings(), memory=session.memory
            )
            result = orchestrator.connect(
                force_explore=request.force_explore, progress=session.set_progress
            )
            with session.lock:
                if session.orchestrator is not None and session.orchestrator is not orchestrator:
                    session.orchestrator.close()
                session.orchestrator = orchestrator
                session.job.update(
                    {
                        "running": False,
                        "message": "Ready",
                        "fraction": 1.0,
                        "result": result,
                    }
                )
        except Exception as err:
            log.exception("Connect failed")
            with session.lock:
                session.job.update(
                    {
                        "running": False,
                        "message": "Failed",
                        "fraction": 0.0,
                        "error": f"{type(err).__name__}: {err}",
                    }
                )

    threading.Thread(target=worker, daemon=True).start()
    return {"started": True}


@app.get("/api/schema")
def schema() -> dict[str, Any]:
    orchestrator = session.require()
    assert orchestrator.snapshot is not None
    return orchestrator.snapshot.to_dict()


@app.get("/api/graph")
def graph() -> dict[str, Any]:
    orchestrator = session.require()
    assert orchestrator.graph is not None
    return orchestrator.graph.to_dict()


@app.get("/api/knowledge")
def knowledge() -> dict[str, Any]:
    return session.require().knowledge_report()


@app.get("/api/relationship")
def relationship(key: str) -> dict[str, Any]:
    found = session.require().explain_relationship(key)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No relationship '{key}'.")
    return found


@app.get("/api/drift")
def drift() -> dict[str, Any]:
    orchestrator = session.require()
    report = DriftDetector(orchestrator.db, orchestrator.memory).check()
    return report.to_dict()


@app.post("/api/ask")
def ask(request: AskRequest) -> JSONResponse:
    orchestrator = session.require()
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="The question is empty.")
    try:
        answer = orchestrator.ask(
            question, max_tables=request.max_tables, hint=request.hint
        )
    except LLMUnavailableError as err:
        raise HTTPException(status_code=503, detail=str(err)) from err
    except Exception as err:  # pragma: no cover - defensive
        log.error("ask failed: %s", traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(err)) from err
    return JSONResponse(_jsonable(answer.to_dict()))


@app.post("/api/sql")
def run_sql(request: SQLRequest) -> dict[str, Any]:
    """Run a read-only statement directly. Useful for verifying a suggestion."""
    orchestrator = session.require()
    settings = get_settings()
    result = orchestrator.db.execute(
        request.sql,
        row_limit=settings.result_row_limit,
        timeout=settings.query_timeout,
    )
    return _jsonable(result.to_dict())


@app.post("/api/forget")
def forget(database_id: str) -> dict[str, Any]:
    session.memory.forget_database(database_id)
    with session.lock:
        if session.orchestrator and session.orchestrator.database_id == database_id:
            session.orchestrator.close()
            session.orchestrator = None
    return {"forgotten": database_id}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ------------------------------------------------------------------- helpers


def _jsonable(value: Any) -> Any:
    """Coerce database values (dates, Decimals, bytes) into JSON-safe forms."""
    import datetime
    import decimal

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
