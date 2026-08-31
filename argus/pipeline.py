"""A minimal state-graph runner -- the fallback pipeline engine.

ARGUS's production query pipeline (``Orchestrator._build_pipeline``) runs on a
real ``langgraph.graph.StateGraph`` by default. This module is the engine that
inspired that node interface in the first place and now serves as its
dependency-free fallback: if ``langgraph`` is not installed, the orchestrator
falls back to the runner defined here, the same way :mod:`argus.agents.llm`
falls back to ``NullClient`` when no API key is configured. It has no runtime
dependency of its own, so this fallback path is always available.

The node signature is identical to LangGraph's (``state -> partial state``),
which is what makes swapping between the two engines transparent to the rest
of the codebase.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

log = logging.getLogger("argus.pipeline")

State = dict[str, Any]
NodeFn = Callable[[State], State | None]
RouterFn = Callable[[State], str]

END = "__end__"


class PipelineError(RuntimeError):
    """Raised for malformed graphs, never for node failures."""


@dataclass
class NodeRun:
    """One executed node, recorded for the decision trace."""

    name: str
    duration_seconds: float
    ok: bool
    note: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "node": self.name,
            "duration_seconds": round(self.duration_seconds, 4),
            "ok": self.ok,
            "note": self.note,
            "error": self.error,
        }


@dataclass
class PipelineTrace:
    """The ordered record of everything a run did."""

    runs: list[NodeRun] = field(default_factory=list)
    started_at: float = field(default_factory=time.monotonic)

    @property
    def duration_seconds(self) -> float:
        return sum(r.duration_seconds for r in self.runs)

    @property
    def failed_node(self) -> str | None:
        for run in self.runs:
            if not run.ok:
                return run.name
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": [r.to_dict() for r in self.runs],
            "duration_seconds": round(self.duration_seconds, 4),
            "failed_node": self.failed_node,
        }


class StateGraph:
    """Register nodes, wire edges, run."""

    def __init__(self, name: str = "pipeline") -> None:
        self.name = name
        self._nodes: dict[str, NodeFn] = {}
        self._edges: dict[str, str] = {}
        self._routers: dict[str, tuple[RouterFn, dict[str, str]]] = {}
        self._entry: str | None = None

    # ------------------------------------------------------------- building

    def add_node(self, name: str, fn: NodeFn) -> "StateGraph":
        if name == END:
            raise PipelineError(f"'{END}' is reserved.")
        if name in self._nodes:
            raise PipelineError(f"Duplicate node: {name}")
        self._nodes[name] = fn
        return self

    def add_edge(self, source: str, target: str) -> "StateGraph":
        self._require_node(source)
        if target != END:
            self._require_node(target)
        if source in self._routers:
            raise PipelineError(f"Node '{source}' already has a conditional edge.")
        self._edges[source] = target
        return self

    def add_conditional_edge(
        self, source: str, router: RouterFn, mapping: dict[str, str]
    ) -> "StateGraph":
        self._require_node(source)
        for target in mapping.values():
            if target != END:
                self._require_node(target)
        if source in self._edges:
            raise PipelineError(f"Node '{source}' already has a plain edge.")
        self._routers[source] = (router, dict(mapping))
        return self

    def set_entry_point(self, name: str) -> "StateGraph":
        self._require_node(name)
        self._entry = name
        return self

    def _require_node(self, name: str) -> None:
        if name not in self._nodes:
            raise PipelineError(f"Unknown node: {name}")

    # -------------------------------------------------------------- running

    def run(self, state: State, *, max_steps: int = 64) -> tuple[State, PipelineTrace]:
        """Execute from the entry point until an edge leads to ``END``.

        A node that raises does not crash the run: the exception is recorded on
        the trace, written into ``state['error']``, and the run stops. Callers
        get a partial result plus a trace explaining exactly where it stopped.
        """
        if self._entry is None:
            raise PipelineError("No entry point set.")

        trace = PipelineTrace()
        current = self._entry
        steps = 0

        while current != END:
            if steps >= max_steps:
                trace.runs.append(
                    NodeRun(
                        name=current,
                        duration_seconds=0.0,
                        ok=False,
                        error=f"Step limit of {max_steps} reached; possible cycle.",
                    )
                )
                state["error"] = f"Pipeline exceeded {max_steps} steps."
                break
            steps += 1

            fn = self._nodes[current]
            started = time.monotonic()
            try:
                update = fn(state)
                if update:
                    state.update(update)
                trace.runs.append(
                    NodeRun(
                        name=current,
                        duration_seconds=time.monotonic() - started,
                        ok=True,
                        note=str(state.pop("_note", "") or ""),
                    )
                )
            except Exception as err:
                log.exception("Node '%s' failed", current)
                trace.runs.append(
                    NodeRun(
                        name=current,
                        duration_seconds=time.monotonic() - started,
                        ok=False,
                        error=f"{type(err).__name__}: {err}",
                    )
                )
                state.setdefault("error", f"{type(err).__name__}: {err}")
                break

            current = self._next(current, state)

        state["trace"] = trace.to_dict()
        return state, trace

    def _next(self, current: str, state: State) -> str:
        if current in self._routers:
            router, mapping = self._routers[current]
            choice = router(state)
            if choice not in mapping:
                raise PipelineError(
                    f"Router for '{current}' returned '{choice}', which is not in "
                    f"{sorted(mapping)}."
                )
            return mapping[choice]
        return self._edges.get(current, END)

    # ------------------------------------------------------------ inspection

    def describe(self) -> dict[str, Any]:
        """A JSON view of the graph, used by the UI to draw the pipeline."""
        edges: list[dict[str, Any]] = []
        for source, target in self._edges.items():
            edges.append({"source": source, "target": target, "condition": None})
        for source, (_, mapping) in self._routers.items():
            for condition, target in mapping.items():
                edges.append(
                    {"source": source, "target": target, "condition": condition}
                )
        return {
            "name": self.name,
            "entry_point": self._entry,
            "nodes": list(self._nodes),
            "edges": edges,
        }

    @property
    def nodes(self) -> Iterable[str]:
        return self._nodes.keys()
