"""The ARGUS orchestrator.

Coordinates every agent and owns the two entry points the rest of the system
uses:

``connect()``  -- attach to a database, reuse or build its schema knowledge.
``ask()``      -- answer one natural-language question end to end.

The question pipeline is a state graph:

    drift_check -> retrieve -> generate -> validate -> reflect

``drift_check`` is what makes persistent memory safe: it re-reads the catalog
before every question and, if the structure moved, re-explores before going
further. ``reflect`` closes the learning loop by confirming or refuting the
hypotheses the query actually depended on.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from .agents.drift import DriftDetector
from .agents.explorer import Explorer
from .agents.generator import GenerationAttempt, SQLGenerator
from .agents.llm import LLMClient, LLMUnavailableError, build_client
from .agents.memory import Memory
from .agents.retriever import SchemaRetriever, hypothesis_subjects
from .agents.schema_graph import SchemaGraph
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
    ) -> None:
        self.settings = settings or get_settings()
        self.db = Database(target, query_timeout=self.settings.query_timeout)
        self.memory = memory or Memory(self.settings.memory_path)
        self.llm = llm if llm is not None else build_client(self.settings.llm)

        self.snapshot: SchemaSnapshot | None = None
        self.graph: SchemaGraph | None = None
        self.retriever: SchemaRetriever | None = None
        self.generator: SQLGenerator | None = None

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
        self.db.dispose()

    # ---------------------------------------------------------------- connect

    def connect(
        self, *, force_explore: bool = False, progress: ProgressFn | None = None
    ) -> dict[str, Any]:
        """Load schema knowledge, exploring only when necessary.

        Returns a summary describing whether memory was reused, and what drift
        (if any) was found.
        """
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

    def _build_pipeline(self) -> StateGraph:
        graph = StateGraph("argus-query")
        graph.add_node("drift_check", self._node_drift_check)
        graph.add_node("retrieve", self._node_retrieve)
        graph.add_node("generate", self._node_generate)
        graph.add_node("reflect", self._node_reflect)

        graph.set_entry_point("drift_check")
        graph.add_edge("drift_check", "retrieve")
        graph.add_conditional_edge(
            "retrieve",
            lambda state: "empty" if not state.get("context") else "ok",
            {"ok": "generate", "empty": END},
        )
        graph.add_edge("generate", "reflect")
        graph.add_edge("reflect", END)
        return graph

    @property
    def pipeline_description(self) -> dict[str, Any]:
        return self._pipeline.describe()

    # ----------------------------------------------------------------- nodes

    def _node_drift_check(self, state: dict[str, Any]) -> dict[str, Any]:
        if state.get("skip_drift_check"):
            state["_note"] = "skipped"
            return {}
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
        subjects = self._subjects_for(context, final)

        if final.succeeded:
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
            self.memory.mark_refuted(self.db.database_id, subjects)
            state["_note"] = f"refuted {len(subjects)} hypothesis subject(s)"
            return {"confirmed_subjects": [], "refuted_subjects": subjects}

        state["_note"] = "failure did not implicate the schema"
        return {"confirmed_subjects": [], "refuted_subjects": []}

    @staticmethod
    def _subjects_for(
        context: RetrievedContext, attempt: GenerationAttempt
    ) -> list[str]:
        """Which stored beliefs did this query actually lean on?

        Only relationships between tables the query really referenced count.
        """
        used = {t.lower() for t in attempt.tables_used}
        if not used:
            used = {t.name.lower() for t in context.tables}
        subjects = [
            rel.key
            for rel in context.relationships
            if rel.child_table.lower() in used and rel.parent_table.lower() in used
        ]
        subjects.extend(t.name for t in context.tables if t.name.lower() in used)
        return sorted(set(subjects))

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
        state, trace = self._pipeline.run(state)

        answer = Answer(
            question=question,
            database_id=self.db.database_id,
            context=state.get("context"),
            drift=state.get("drift"),
            attempts=state.get("attempts") or [],
            trace=trace.to_dict(),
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

        schema_confidence = 1.0
        if answer.context and answer.context.relationships:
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
