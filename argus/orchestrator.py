"""The ARGUS orchestrator.

Coordinates every agent and owns the two entry points the rest of the system
uses:

``connect()``  -- attach to a database, reuse or build its schema knowledge.
``ask()``      -- answer one natural-language question end to end.

The question pipeline is a state graph:

    drift_check -> retrieve -> generate -> validate -> reflect

``drift_check`` is what makes persistent memory safe. On PostgreSQL with the
ARGUS event triggers installed, a background listener is told about every DDL
command as it commits and re-explores just the tables it touched, so the node
only reports what the listener already applied. Otherwise (SQLite, missing
triggers, or the listening connection is down) it re-reads the catalog before
every question and, if the structure moved, re-explores before going further.
``reflect`` closes the learning loop by confirming or refuting the hypotheses
the query actually depended on.
"""

from __future__ import annotations

import logging
import operator
import threading
import time
from dataclasses import dataclass, field
from typing import Annotated, Any, Callable, TypedDict

try:
    from langgraph.graph import END as LANGGRAPH_END
    from langgraph.graph import StateGraph as LangGraphStateGraph

    _LANGGRAPH_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only without the dependency
    LangGraphStateGraph = None  # type: ignore[assignment]
    LANGGRAPH_END = None
    _LANGGRAPH_AVAILABLE = False

from .agents.drift import DriftDetector, apply_schema_changes
from .agents.drift_listener import (
    SchemaChange,
    SchemaChangeListener,
    TriggerCheckError,
    is_postgres,
    missing_triggers,
)
from .agents.explorer import Explorer, catalog_schema
from .agents.generator import GenerationAttempt, SQLGenerator
from .agents.llm import LLMClient, LLMUnavailableError, build_client
from .agents.memory import Memory
from .agents.retriever import SchemaRetriever, hypothesis_subjects
from .agents.schema_graph import SchemaGraph
from .agents.sql_usage import SqlUsage, analyse_sql, missing_identifier
from .config import Settings, get_settings
from .db import Database
from .models import (
    DriftReport,
    HypothesisKind,
    HypothesisStatus,
    RetrievedContext,
    SchemaSnapshot,
)
from .pipeline import END, StateGraph

log = logging.getLogger("argus.orchestrator")

ProgressFn = Callable[[str, float], None]
#: Called from the listener thread after a DDL notification was handled.
DriftFn = Callable[[dict[str, Any]], None]


class _ArgusState(TypedDict, total=False):
    """The graph's shared state.

    Every field but ``trace_runs`` follows LangGraph's default reducer
    (last write wins), which is exactly the ``state.update(update)`` merge
    the dependency-free engine in :mod:`argus.pipeline` also uses -- so the
    two engines behave identically from the orchestrator's point of view.
    ``trace_runs`` accumulates one entry per node instead, so the decision
    trace records the whole run rather than only its last node.
    """

    question: str
    max_tables: int
    hint: str
    skip_drift_check: bool
    context: Any
    drift: Any
    attempts: list[Any]
    error: str | None
    confirmed_subjects: list[str]
    refuted_subjects: list[str]
    trace_runs: Annotated[list[dict[str, Any]], operator.add]
    _crashed: bool  # set only by _LangGraphPipeline when a node raised unexpectedly


def _trace_from_runs(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Reconstruct the same trace shape :class:`~argus.pipeline.PipelineTrace`
    produces, so the CLI, the web UI, and ``Answer.to_dict()`` don't need to
    know which pipeline engine actually ran."""
    failed = next((r["node"] for r in runs if not r["ok"]), None)
    return {
        "nodes": runs,
        "duration_seconds": round(sum(r["duration_seconds"] for r in runs), 4),
        "failed_node": failed,
    }


class _LangGraphPipeline:
    """Runs the query pipeline on a real, compiled ``langgraph.graph.StateGraph``.

    The node functions themselves (``Orchestrator._node_*``) are untouched --
    they already have LangGraph's node signature, ``state -> partial state``.
    This wrapper only adds tracing (duration, note, error per node) around
    each one, and translates LangGraph's result back into the trace shape the
    rest of ARGUS expects.
    """

    def __init__(self, name: str, nodes: dict[str, Callable[[dict], dict | None]],
                 entry: str, edges: list[tuple[str, str]],
                 conditional: dict[str, tuple[Callable[[dict], str], dict[str, str]]]) -> None:
        self.name = name
        self._description = self._describe(entry, edges, conditional)

        graph = LangGraphStateGraph(_ArgusState)
        for node_name, fn in nodes.items():
            graph.add_node(node_name, self._traced(node_name, fn))
        graph.set_entry_point(entry)

        # Every edge -- plain or conditional -- is installed as a conditional
        # edge guarded by "_crashed". pipeline.StateGraph.run() stops the run
        # the instant a node raises; LangGraph has no such built-in concept,
        # it just keeps calling whatever the graph says is next. Without this
        # guard, a node that raises unexpectedly would still be followed by
        # every downstream node running against a state that node never got
        # to produce -- silently, since our wrapper below never lets the
        # exception itself reach LangGraph. The guard restores parity.
        _CRASH = "__crashed__"
        for source, target in edges:
            resolved = self._langgraph_target(target)
            graph.add_conditional_edges(
                source,
                self._guard(lambda state: "go"),
                {"go": resolved, _CRASH: LANGGRAPH_END},
            )
        for source, (router, mapping) in conditional.items():
            resolved_mapping = {
                choice: self._langgraph_target(target) for choice, target in mapping.items()
            }
            resolved_mapping[_CRASH] = LANGGRAPH_END
            graph.add_conditional_edges(source, self._guard(router), resolved_mapping)

        self._compiled = graph.compile()

    @staticmethod
    def _guard(router: Callable[[dict], str]) -> Callable[[dict], str]:
        """Force any node whose wrapper caught an exception straight to END."""

        def guarded(state: dict) -> str:
            if state.get("_crashed"):
                return "__crashed__"
            return router(state)

        return guarded

    @staticmethod
    def _langgraph_target(target: str) -> str:
        return LANGGRAPH_END if target == END else target

    @staticmethod
    def _traced(name: str, fn: Callable[[dict], dict | None]) -> Callable[[dict], dict]:
        def wrapper(state: dict) -> dict:
            state.pop("_note", None)
            started = time.monotonic()
            try:
                update = dict(fn(state) or {})
                note = str(state.pop("_note", "") or "")
                update["trace_runs"] = [
                    {
                        "node": name,
                        "duration_seconds": round(time.monotonic() - started, 4),
                        "ok": True,
                        "note": note,
                        "error": None,
                    }
                ]
                return update
            except Exception as err:  # matches pipeline.StateGraph: never crashes the run
                log.exception("Node '%s' failed", name)
                return {
                    "error": f"{type(err).__name__}: {err}",
                    "_crashed": True,
                    "trace_runs": [
                        {
                            "node": name,
                            "duration_seconds": round(time.monotonic() - started, 4),
                            "ok": False,
                            "note": "",
                            "error": f"{type(err).__name__}: {err}",
                        }
                    ],
                }

        return wrapper

    def run(self, state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        state.setdefault("trace_runs", [])
        result = self._compiled.invoke(state)
        trace = _trace_from_runs(result.get("trace_runs", []))
        result["trace"] = trace
        return result, trace

    @staticmethod
    def _describe(
        entry: str,
        edges: list[tuple[str, str]],
        conditional: dict[str, tuple[Callable[[dict], str], dict[str, str]]],
    ) -> dict[str, Any]:
        described_edges = [
            {"source": source, "target": target, "condition": None} for source, target in edges
        ]
        for source, (_, mapping) in conditional.items():
            for condition, target in mapping.items():
                described_edges.append(
                    {"source": source, "target": target, "condition": condition}
                )
        nodes = list(dict.fromkeys(
            [entry]
            + [s for s, _ in edges]
            + [t for _, t in edges if t != END]
            + list(conditional)
            + [t for _, m in conditional.values() for t in m.values() if t != END]
        ))
        return {"name": "argus-query", "entry_point": entry, "nodes": nodes, "edges": described_edges}

    def describe(self) -> dict[str, Any]:
        return self._description


@dataclass
class Answer:
    """Everything one question produced, including why."""

    question: str
    database_id: str
    sql: str | None = None
    reasoning: str = ""
    join_path: str = ""
    assumptions: list[str] = field(default_factory=list)
    tables_used: list[str] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    confidence: float = 0.0
    succeeded: bool = False
    error: str | None = None
    attempts: list[GenerationAttempt] = field(default_factory=list)
    context: RetrievedContext | None = None
    drift: DriftReport | None = None
    trace: dict[str, Any] = field(default_factory=dict)
    confirmed_subjects: list[str] = field(default_factory=list)
    refuted_subjects: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "database_id": self.database_id,
            "sql": self.sql,
            "reasoning": self.reasoning,
            "join_path": self.join_path,
            "assumptions": self.assumptions,
            "tables_used": self.tables_used,
            "columns": self.columns,
            "rows": self.rows,
            "row_count": self.row_count,
            "truncated": self.truncated,
            "confidence": round(self.confidence, 4),
            "succeeded": self.succeeded,
            "error": self.error,
            "attempt_count": len(self.attempts),
            "attempts": [a.to_dict() for a in self.attempts],
            "context": self.context.to_dict() if self.context else None,
            "drift": self.drift.to_dict() if self.drift else None,
            "trace": self.trace,
            "confirmed_subjects": self.confirmed_subjects,
            "refuted_subjects": self.refuted_subjects,
        }


class Orchestrator:
    """Owns one database connection and the knowledge attached to it."""

    def __init__(
        self,
        target: str,
        *,
        settings: Settings | None = None,
        memory: Memory | None = None,
        llm: LLMClient | None = None,
        on_drift: DriftFn | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.db = Database(target, query_timeout=self.settings.query_timeout)
        self.memory = memory or Memory(self.settings.memory_path)
        self.llm = llm if llm is not None else build_client(self.settings.llm)

        self.snapshot: SchemaSnapshot | None = None
        self.graph: SchemaGraph | None = None
        self.retriever: SchemaRetriever | None = None
        self.generator: SQLGenerator | None = None

        # Guards the installed snapshot: the listener thread swaps it while
        # ask() may be reading it.
        self._lock = threading.RLock()
        self._listener: SchemaChangeListener | None = None
        self._schema: str | None = None
        self._pending_drift: DriftReport | None = None
        self._on_drift = on_drift
        self.drift_mode = "per_question"
        self.drift_mode_reason = "catalog is re-read before every question"

        self.memory.register_database(self.db.database_id, self.db.dialect, self.db.url)
        self._pipeline = self._build_pipeline()

    # ------------------------------------------------------------- lifecycle

    @property
    def database_id(self) -> str:
        return self.db.database_id

    @property
    def ready(self) -> bool:
        return self.snapshot is not None

    def close(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        self.db.dispose()

    # ---------------------------------------------------------------- connect

    def connect(
        self,
        *,
        force_explore: bool = False,
        progress: ProgressFn | None = None,
        listen: bool | None = None,
    ) -> dict[str, Any]:
        """Load schema knowledge, exploring only when necessary.

        Memory is always checked against the catalog here, since DDL committed
        while ARGUS was not running reached no listener. On PostgreSQL the DDL
        listener is then started (``listen``, default ``settings.live_drift``).

        Returns a summary describing whether memory was reused, what drift (if
        any) was found, and how drift will be detected from now on.
        """
        with self._lock:
            outcome = self._connect(force_explore=force_explore, progress=progress)
        if listen if listen is not None else self.settings.live_drift:
            self._start_listener()
        outcome["drift_mode"] = self.drift_status
        return outcome

    def _connect(
        self, *, force_explore: bool, progress: ProgressFn | None
    ) -> dict[str, Any]:
        def report(message: str, fraction: float) -> None:
            log.info("%s", message)
            if progress:
                progress(message, fraction)

        outcome: dict[str, Any] = {
            "database_id": self.db.database_id,
            "dialect": self.db.dialect,
            "reused_memory": False,
            "explored": False,
        }

        drift: DriftReport | None = None
        cached = None if force_explore else self.memory.load_snapshot(self.db.database_id)

        if cached is not None:
            report("Found existing schema knowledge; checking for drift", 0.1)
            drift = DriftDetector(self.db, self.memory).check()
            outcome["drift"] = drift.to_dict()
            if not drift.changed:
                self._install(cached)
                outcome["reused_memory"] = True
                report(
                    f"Reused knowledge of {len(cached.tables)} table(s) "
                    f"from {cached.explored_at}",
                    1.0,
                )
                outcome["snapshot"] = self._snapshot_summary(cached)
                outcome["stats"] = self.memory.stats(self.db.database_id)
                return outcome
            report(drift.summary + " Re-exploring.", 0.15)

        snapshot = Explorer(self.db, self.settings.exploration).explore(progress=report)
        self.memory.save_snapshot(snapshot, url=self.db.url)
        written = self.memory.record_snapshot_hypotheses(snapshot)
        self._install(snapshot)

        outcome["explored"] = True
        outcome["hypotheses_written"] = written
        outcome["snapshot"] = self._snapshot_summary(snapshot)
        outcome["stats"] = self.memory.stats(self.db.database_id)
        if drift is not None:
            outcome["drift"] = drift.to_dict()
        return outcome

    def _install(self, snapshot: SchemaSnapshot) -> None:
        self.snapshot = snapshot
        self.graph = SchemaGraph(snapshot)
        self.retriever = SchemaRetriever(snapshot, self.graph)
        self.generator = SQLGenerator(self.db, self.retriever, self.llm, self.settings)

    # ------------------------------------------------------- live drift (pg)

    @property
    def listening(self) -> bool:
        """True while DDL notifications are arriving; the per-question check is off."""
        return self._listener is not None and self._listener.healthy

    @property
    def drift_status(self) -> dict[str, Any]:
        if self._listener is not None and not self._listener.healthy:
            return {
                "mode": "per_question",
                "reason": "DDL listener is reconnecting; checking the catalog before "
                "every question meanwhile",
            }
        return {"mode": self.drift_mode, "reason": self.drift_mode_reason}

    def _start_listener(self) -> None:
        """Switch to push-based drift detection when the database supports it."""
        if self._listener is not None or not is_postgres(self.db):
            return
        try:
            missing = missing_triggers(self.db)
        except TriggerCheckError as err:
            self.drift_mode = "per_question"
            self.drift_mode_reason = f"could not check for the event triggers ({err})"
            log.warning("Live drift detection unavailable: %s", self.drift_mode_reason)
            return
        if missing:
            self.drift_mode = "per_question"
            self.drift_mode_reason = (
                f"event trigger(s) {', '.join(missing)} not installed in this "
                "database; an administrator can install them with the SQL from "
                "`python -m argus drift-setup`"
            )
            log.warning("Live drift detection unavailable: %s", self.drift_mode_reason)
            return

        self._schema = catalog_schema(self.db)
        self._listener = SchemaChangeListener(self.db.url, self._on_schema_change)
        self._listener.start()
        self.drift_mode = "listener"
        self.drift_mode_reason = "DDL notifications via LISTEN/NOTIFY"
        # Until the first LISTEN is up, the per-question check stays in force
        # (drift_check consults listening, not drift_mode).
        if not self._listener.wait_until_listening(timeout=5.0):
            log.warning("DDL listener not up yet; using the per-question check meanwhile")

    def _on_schema_change(self, changes: list[SchemaChange] | None) -> None:
        """Listener callback: re-explore the tables a DDL batch touched."""
        tables: set[str] | None
        if changes is None or any(c.table is None for c in changes):
            tables = None  # re-read every table's structure
        else:
            # DDL in schemas ARGUS does not read is irrelevant to it.
            tables = {
                f"{c.schema}.{c.table}" if self._schema else c.table
                for c in changes
                if c.table and (self._schema is None or c.schema == self._schema)
            }
            if not tables:
                return

        with self._lock:
            if self.snapshot is None:
                return
            report, refreshed = apply_schema_changes(
                self.db, self.memory, self.snapshot, tables,
                settings=self.settings.exploration,
            )
            if refreshed is not None:
                self._install(refreshed)
                self._pending_drift = report

        if refreshed is not None:
            log.info("%s Schema knowledge updated from DDL notification.", report.summary)
        if self._on_drift is not None and (changes is not None or report.changed):
            try:
                self._on_drift(
                    {
                        "report": report.to_dict(),
                        "changes": [c.to_dict() for c in changes] if changes else [],
                        "refreshed": refreshed is not None,
                    }
                )
            except Exception:  # pragma: no cover - a UI hook must not break the listener
                log.exception("on_drift callback failed")

    @staticmethod
    def _snapshot_summary(snapshot: SchemaSnapshot) -> dict[str, Any]:
        declared = sum(1 for r in snapshot.relationships if r.declared)
        return {
            "database_id": snapshot.database_id,
            "dialect": snapshot.dialect,
            "fingerprint": snapshot.fingerprint,
            "explored_at": snapshot.explored_at,
            "duration_seconds": round(snapshot.duration_seconds, 3),
            "table_count": len(snapshot.tables),
            "column_count": snapshot.column_count,
            "row_total": sum(t.row_count for t in snapshot.tables),
            "relationship_count": len(snapshot.relationships),
            "declared_relationships": declared,
            "inferred_relationships": len(snapshot.relationships) - declared,
        }

    # -------------------------------------------------------------- pipeline

    def _build_pipeline(self) -> "StateGraph | _LangGraphPipeline":
        """Build the query pipeline on LangGraph when it is installed.

        LangGraph is a listed project dependency and is used by default. The
        dependency-free engine in :mod:`argus.pipeline` -- which the node
        functions below were written against in the first place, since it
        shares LangGraph's ``state -> partial state`` node signature -- is
        kept only as a fallback for an environment where the dependency
        could not be installed, the same way :mod:`argus.agents.llm` falls
        back to ``NullClient`` when no API key is configured.
        """
        nodes = {
            "drift_check": self._node_drift_check,
            "retrieve": self._node_retrieve,
            "generate": self._node_generate,
            "reflect": self._node_reflect,
        }
        edges = [("drift_check", "retrieve"), ("generate", "reflect"), ("reflect", END)]
        conditional = {
            "retrieve": (
                lambda state: "empty" if not state.get("context") else "ok",
                {"ok": "generate", "empty": END},
            ),
        }

        if _LANGGRAPH_AVAILABLE:
            return _LangGraphPipeline("argus-query", nodes, "drift_check", edges, conditional)

        log.warning("langgraph is not installed; falling back to the built-in pipeline engine.")
        graph = StateGraph("argus-query")
        for name, fn in nodes.items():
            graph.add_node(name, fn)
        graph.set_entry_point("drift_check")
        for source, target in edges:
            graph.add_edge(source, target)
        for source, (router, mapping) in conditional.items():
            graph.add_conditional_edge(source, router, mapping)
        return graph

    @property
    def pipeline_description(self) -> dict[str, Any]:
        return self._pipeline.describe()

    # ----------------------------------------------------------------- nodes

    def _node_drift_check(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("skip_drift_check"):
            state["_note"] = "skipped"
            return {}
        if self.listening:
            # The listener has already applied any DDL; report it once.
            report, self._pending_drift = self._pending_drift, None
            if report is None:
                state["_note"] = "live listener: no DDL since the last question"
                return {}
            state["_note"] = "live listener: " + report.summary + " Already applied."
            return {"drift": report}

        report = DriftDetector(self.db, self.memory).check()
        if report.changed:
            log.info("%s Re-exploring before answering.", report.summary)
            snapshot = Explorer(self.db, self.settings.exploration).explore()
            self.memory.save_snapshot(snapshot, url=self.db.url)
            self.memory.record_snapshot_hypotheses(snapshot)
            self._install(snapshot)
            state["_note"] = report.summary + " Schema knowledge rebuilt."
        else:
            state["_note"] = "no drift"
        return {"drift": report}

    def _node_retrieve(self, state: dict[str, Any]) -> dict[str, Any]:
        if self.retriever is None:
            raise RuntimeError("connect() must be called before ask().")
        context = self.retriever.retrieve(
            state["question"],
            hint=state.get("hint", ""),
            max_tables=state.get("max_tables", 8),
        )
        state["_note"] = (
            f"selected {len(context.tables)} table(s): "
            + ", ".join(t.name for t in context.tables)
        )
        if not context.tables:
            return {"context": None, "error": "No tables matched the question."}
        return {"context": context}

    def _node_generate(self, state: dict[str, Any]) -> dict[str, Any]:
        if self.generator is None:
            raise RuntimeError("connect() must be called before ask().")
        try:
            attempts = self.generator.generate(
                state["question"], state["context"], hint=state.get("hint", "")
            )
        except LLMUnavailableError as err:
            state["_note"] = "LLM unavailable"
            return {"attempts": [], "error": str(err)}

        succeeded = any(a.succeeded for a in attempts)
        state["_note"] = (
            f"{len(attempts)} attempt(s), " + ("succeeded" if succeeded else "failed")
        )
        return {"attempts": attempts}

    def _node_reflect(self, state: dict[str, Any]) -> dict[str, Any]:
        """Update memory based on what actually happened."""
        context: RetrievedContext | None = state.get("context")
        attempts: list[GenerationAttempt] = state.get("attempts") or []
        if context is None or not attempts:
            state["_note"] = "nothing to reflect on"
            return {"confirmed_subjects": [], "refuted_subjects": []}

        final = attempts[-1]

        if final.succeeded:
            subjects = self._subjects_for(context, final)
            self.memory.mark_confirmed(self.db.database_id, subjects)
            state["_note"] = f"confirmed {len(subjects)} hypothesis subject(s)"
            return {"confirmed_subjects": subjects, "refuted_subjects": []}

        # Only refute when the error implicates the schema itself. A syntax
        # error or a timeout says nothing about whether a relationship is real.
        message = (final.error or "").lower()
        implicates_schema = any(
            marker in message
            for marker in ("no such column", "no such table", "does not exist", "unknown column")
        )
        if implicates_schema:
            subjects = self._refuted_subjects_for(context, final)
            self.memory.mark_refuted(self.db.database_id, subjects)
            state["_note"] = (
                f"refuted {len(subjects)} hypothesis subject(s)"
                if subjects
                else "the missing name is not part of any stored belief"
            )
            return {"confirmed_subjects": [], "refuted_subjects": subjects}

        state["_note"] = "failure did not implicate the schema"
        return {"confirmed_subjects": [], "refuted_subjects": []}

    def _usage(self, context: RetrievedContext, attempt: GenerationAttempt) -> tuple[SqlUsage, list]:
        """Parse the attempt's SQL against the known schema.

        Returns the usage and the relationships it can be matched against:
        the whole snapshot's, since the query may join on any known edge.
        """
        tables = self.snapshot.tables if self.snapshot is not None else context.tables
        relationships = (
            self.snapshot.relationships if self.snapshot is not None else context.relationships
        )
        schema = {t.name.lower(): {c.name.lower() for c in t.columns} for t in tables}
        return analyse_sql(attempt.sql, self.db.dialect, schema), list(relationships)

    @staticmethod
    def _joined(usage: SqlUsage, rel: Any) -> bool:
        return usage.joins(
            (rel.child_table.lower(), rel.child_column.lower()),
            (rel.parent_table.lower(), rel.parent_column.lower()),
        )

    def _subjects_for(
        self, context: RetrievedContext, attempt: GenerationAttempt
    ) -> list[str]:
        """Which stored beliefs did this successful query actually lean on?

        A relationship counts only when the SQL equates its two columns -- in
        a JOIN ... ON, a WHERE, a USING, or an IN-subquery. Merely reading
        both tables is not evidence for an edge the query never joined on.
        Tables count when the SQL reads them; if the SQL cannot be parsed,
        the tables the model reported using stand in for them.
        """
        usage, relationships = self._usage(context, attempt)
        subjects = [rel.key for rel in relationships if self._joined(usage, rel)]
        used = usage.tables if usage.parsed else {t.lower() for t in attempt.tables_used}
        subjects.extend(t.name for t in context.tables if t.name.lower() in used)
        return sorted(set(subjects))

    def _refuted_subjects_for(
        self, context: RetrievedContext, attempt: GenerationAttempt
    ) -> list[str]:
        """Which stored beliefs does this schema error actually implicate?

        Only relationships the SQL joined on are candidates. When the error
        names the missing column, just the joined relationships that use a
        column of that name are refuted -- a bad column elsewhere in the
        query says nothing about its joins. A missing table refutes that
        table's own belief (if ARGUS holds one) and the joins through it.
        """
        usage, relationships = self._usage(context, attempt)
        joined = [rel for rel in relationships if self._joined(usage, rel)]
        column, table = missing_identifier(attempt.error)

        if column is not None:
            implicated = [
                rel for rel in joined
                if column in (rel.child_column.lower(), rel.parent_column.lower())
            ]
            return sorted({rel.key for rel in implicated})
        if table is not None:
            subjects = {
                rel.key for rel in joined
                if table in (rel.child_table.lower(), rel.parent_table.lower())
            }
            subjects.update(t.name for t in context.tables if t.name.lower() == table)
            return sorted(subjects)
        return sorted({rel.key for rel in joined})

    # -------------------------------------------------------------------- ask

    def ask(
        self,
        question: str,
        *,
        max_tables: int = 8,
        hint: str = "",
        skip_drift_check: bool = False,
    ) -> Answer:
        """Answer one natural-language question."""
        if not self.ready:
            self.connect()

        state: dict[str, Any] = {
            "question": question,
            "max_tables": max_tables,
            "hint": hint,
            "skip_drift_check": skip_drift_check,
        }
        # A DDL notification arriving mid-question waits for the answer, so
        # one question never sees two different snapshots.
        with self._lock:
            state, trace = self._pipeline.run(state)
        trace_dict = trace.to_dict() if hasattr(trace, "to_dict") else trace

        answer = Answer(
            question=question,
            database_id=self.db.database_id,
            context=state.get("context"),
            drift=state.get("drift"),
            attempts=state.get("attempts") or [],
            trace=trace_dict,
            confirmed_subjects=state.get("confirmed_subjects") or [],
            refuted_subjects=state.get("refuted_subjects") or [],
            error=state.get("error"),
        )

        if answer.attempts:
            final = answer.attempts[-1]
            answer.sql = final.sql or None
            answer.reasoning = final.reasoning
            answer.join_path = final.join_path
            answer.assumptions = final.assumptions
            answer.tables_used = final.tables_used
            answer.succeeded = final.succeeded
            if final.result is not None:
                answer.columns = final.result.columns
                answer.rows = final.result.rows
                answer.row_count = final.result.row_count
                answer.truncated = final.result.truncated
            if not final.succeeded and not answer.error:
                answer.error = final.error
            answer.confidence = self._confidence(answer, final)

        self.memory.log_query(
            self.db.database_id,
            question,
            answer.sql,
            answer.succeeded,
            attempts=len(answer.attempts),
            error=answer.error,
            tables_used=answer.tables_used,
            trace=answer.trace,
        )
        return answer

    def _confidence(self, answer: Answer, final: GenerationAttempt) -> float:
        """Blend schema confidence, model confidence, and repair effort.

        Reported to the user alongside the SQL so a low-confidence answer is
        visibly low-confidence.
        """
        if not final.succeeded:
            return 0.0

        # The schema side is only as sure as the weakest relationship the
        # query actually joined on; edges it did not use say nothing about it.
        schema_confidence = 1.0
        if answer.context is not None:
            usage, relationships = self._usage(answer.context, final)
            if usage.parsed:
                relevant = [r.confidence for r in relationships if self._joined(usage, r)]
            else:
                used = {t.lower() for t in final.tables_used} or {
                    t.name.lower() for t in answer.context.tables
                }
                relevant = [
                    r.confidence
                    for r in answer.context.relationships
                    if r.child_table.lower() in used and r.parent_table.lower() in used
                ]
            if relevant:
                schema_confidence = min(relevant)

        model_confidence = final.model_confidence if final.model_confidence > 0 else 0.75
        # Each repair round costs confidence: the first draft was wrong.
        repair_penalty = 0.9 ** (final.attempt - 1)

        return round(
            min(0.99, (0.55 * schema_confidence + 0.45 * model_confidence) * repair_penalty),
            4,
        )

    # ------------------------------------------------------------- reporting

    def knowledge_report(self) -> dict[str, Any]:
        """Everything the UI needs to render the memory panel."""
        database_id = self.db.database_id
        hypotheses = self.memory.hypotheses(database_id)
        return {
            "database_id": database_id,
            "dialect": self.db.dialect,
            "stats": self.memory.stats(database_id),
            "snapshot": self._snapshot_summary(self.snapshot) if self.snapshot else None,
            "graph": self.graph.to_dict() if self.graph else None,
            "hypotheses": [h.to_dict() for h in hypotheses],
            "by_kind": {
                kind.value: len([h for h in hypotheses if h.kind == kind])
                for kind in HypothesisKind
            },
            "by_status": {
                status.value: len([h for h in hypotheses if h.status == status])
                for status in HypothesisStatus
            },
            "recent_queries": self.memory.recent_queries(database_id, limit=15),
            "pipeline": self.pipeline_description,
            "drift_mode": self.drift_status,
            "llm_available": bool(getattr(self.llm, "available", False)),
            "llm_model": getattr(self.llm, "model", "unconfigured"),
        }

    def explain_relationship(self, key: str) -> dict[str, Any] | None:
        """The full evidence trail behind one believed relationship."""
        if self.snapshot is None:
            return None
        for rel in self.snapshot.relationships:
            if rel.key.lower() == key.lower():
                stored = [
                    h
                    for h in self.memory.hypotheses(
                        self.db.database_id, kind=HypothesisKind.FOREIGN_KEY
                    )
                    if h.subject.lower() == key.lower()
                ]
                return {
                    "relationship": rel.to_dict(),
                    "hypothesis": stored[0].to_dict() if stored else None,
                }
        return None
