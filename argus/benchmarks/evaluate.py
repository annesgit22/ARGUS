"""Benchmark evaluation.

Two things get measured, and they are worth keeping separate.

**Schema discovery** is what ARGUS's deterministic half is responsible for.
It runs without an LLM and without an API key: for every database in the
benchmark it explores from scratch and compares the relationships it inferred
against the foreign keys the benchmark actually declares. Because Spider and
BIRD *do* ship declared foreign keys, they double as ground truth -- ARGUS is
run against a connection that hides them, and scored on how much it recovers.

**Execution accuracy** is the standard Text-to-SQL metric: run the generated
query and the gold query, and compare the result sets. It needs an LLM.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from sqlalchemy import inspect

from ..agents.explorer import Explorer
from ..agents.memory import Memory
from ..config import Settings, get_settings
from ..db import Database
from ..orchestrator import Orchestrator
from .loader import Benchmark, BenchmarkExample

log = logging.getLogger("argus.evaluate")

ProgressFn = Callable[[str], None]


# ------------------------------------------------------------ ground truth


def declared_foreign_keys(database: Database) -> set[str]:
    """Read the benchmark's own declared foreign keys as ground truth."""
    inspector = inspect(database.engine)
    truth: set[str] = set()
    for table in inspector.get_table_names():
        if table.startswith("sqlite_"):
            continue
        try:
            fks = inspector.get_foreign_keys(table) or []
        except Exception:
            continue
        for fk in fks:
            parent = fk.get("referred_table")
            child_cols = fk.get("constrained_columns") or []
            parent_cols = fk.get("referred_columns") or []
            if not parent or len(child_cols) != len(parent_cols):
                continue
            for child_col, parent_col in zip(child_cols, parent_cols):
                truth.add(f"{table}.{child_col}->{parent}.{parent_col}".lower())
    return truth


def _undirected(key: str) -> frozenset[str]:
    child, _, parent = key.partition("->")
    return frozenset({child.strip().lower(), parent.strip().lower()})


# --------------------------------------------------------- schema discovery


@dataclass
class DiscoveryResult:
    db_id: str
    table_count: int = 0
    truth_count: int = 0
    found_count: int = 0
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0
    matched: list[str] = field(default_factory=list)
    missed: list[str] = field(default_factory=list)
    spurious: list[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    error: str | None = None

    @property
    def precision(self) -> float:
        denominator = self.true_positives + self.false_positives
        return self.true_positives / denominator if denominator else 1.0

    @property
    def recall(self) -> float:
        denominator = self.true_positives + self.false_negatives
        return self.true_positives / denominator if denominator else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "db_id": self.db_id,
            "table_count": self.table_count,
            "truth_count": self.truth_count,
            "found_count": self.found_count,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "matched": self.matched,
            "missed": self.missed,
            "spurious": self.spurious,
            "duration_seconds": round(self.duration_seconds, 3),
            "error": self.error,
        }


def evaluate_discovery(
    benchmark: Benchmark,
    *,
    db_ids: Sequence[str] | None = None,
    limit: int | None = None,
    settings: Settings | None = None,
    direction_sensitive: bool = False,
    progress: ProgressFn | None = None,
) -> dict[str, Any]:
    """Score relationship discovery across a benchmark's databases.

    ``direction_sensitive=False`` (the default) counts a relationship as
    correct when it links the right pair of columns, whether or not the
    child/parent orientation matches. Orientation is not recoverable from
    values alone when both columns are unique, so the standard metric in the
    inclusion-dependency literature is undirected.
    """
    settings = settings or get_settings()
    chosen = sorted(db_ids) if db_ids else sorted(benchmark.databases)
    if limit is not None:
        chosen = chosen[:limit]

    results: list[DiscoveryResult] = []
    for position, db_id in enumerate(chosen, start=1):
        path = benchmark.database_path(db_id)
        if path is None:
            continue
        if progress:
            progress(f"[{position}/{len(chosen)}] exploring {db_id}")

        result = DiscoveryResult(db_id=db_id)
        started = time.monotonic()
        database = None
        try:
            database = Database(str(path), query_timeout=settings.query_timeout)
            # Ground truth first, then explore *blind*: the explorer must not
            # be allowed to read the answer key it is being scored against.
            truth = declared_foreign_keys(database)
            snapshot = Explorer(
                database, settings.exploration, use_declared=False
            ).explore()
            inferred = {r.key.lower() for r in snapshot.relationships if not r.declared}

            if direction_sensitive:
                found_set = inferred
                truth_set = truth
            else:
                found_set = {_undirected(k) for k in inferred}
                truth_set = {_undirected(k) for k in truth}

            hits = found_set & truth_set
            result.table_count = len(snapshot.tables)
            result.truth_count = len(truth_set)
            result.found_count = len(found_set)
            result.true_positives = len(hits)
            result.false_positives = len(found_set - truth_set)
            result.false_negatives = len(truth_set - found_set)
            result.matched = sorted(_render(k) for k in hits)
            result.missed = sorted(_render(k) for k in (truth_set - found_set))
            result.spurious = sorted(_render(k) for k in (found_set - truth_set))
        except Exception as err:
            log.exception("Discovery failed for %s", db_id)
            result.error = f"{type(err).__name__}: {err}"
        finally:
            if database is not None:
                database.dispose()
            result.duration_seconds = time.monotonic() - started

        results.append(result)

    scored = [r for r in results if r.error is None]
    tp = sum(r.true_positives for r in scored)
    fp = sum(r.false_positives for r in scored)
    fn = sum(r.false_negatives for r in scored)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0

    return {
        "benchmark": benchmark.name,
        "databases_evaluated": len(scored),
        "databases_failed": len(results) - len(scored),
        "direction_sensitive": direction_sensitive,
        "micro": {
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4)
            if (precision + recall)
            else 0.0,
        },
        "macro": {
            "precision": round(_mean(r.precision for r in scored), 4),
            "recall": round(_mean(r.recall for r in scored), 4),
            "f1": round(_mean(r.f1 for r in scored), 4),
        },
        "total_duration_seconds": round(sum(r.duration_seconds for r in results), 2),
        "per_database": [r.to_dict() for r in results],
    }


def _render(key: Any) -> str:
    if isinstance(key, frozenset):
        return " <-> ".join(sorted(key))
    return str(key)


def _mean(values: Any) -> float:
    collected = list(values)
    return sum(collected) / len(collected) if collected else 0.0


# ------------------------------------------------------- execution accuracy


def result_signature(rows: Sequence[Sequence[Any]], *, ordered: bool) -> Any:
    """Canonicalise a result set so two queries can be compared.

    Values are stringified because the same number can come back as ``1``,
    ``1.0``, or ``Decimal('1')`` depending on the query shape.
    """
    def cell(value: Any) -> str:
        if value is None:
            return "\x00NULL"
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, float):
            return f"{value:.6f}".rstrip("0").rstrip(".")
        if isinstance(value, int):
            return str(value)
        try:
            as_float = float(str(value))
            if as_float.is_integer():
                return str(int(as_float))
            return f"{as_float:.6f}".rstrip("0").rstrip(".")
        except (TypeError, ValueError):
            return str(value).strip()

    normalised = [tuple(cell(v) for v in row) for row in rows]
    return normalised if ordered else sorted(normalised)


def results_match(
    predicted: Sequence[Sequence[Any]],
    gold: Sequence[Sequence[Any]],
    *,
    ordered: bool = False,
) -> bool:
    """Execution accuracy comparison, tolerant of column order.

    A prediction matches when its rows equal the gold rows, allowing for the
    columns to be in a different order -- which the standard Spider and BIRD
    evaluators also permit.
    """
    if len(predicted) != len(gold):
        return False
    if not gold:
        return True
    if len(predicted[0]) != len(gold[0]):
        return False

    if result_signature(predicted, ordered=ordered) == result_signature(gold, ordered=ordered):
        return True

    # Try to match by permuting the predicted columns onto the gold ones.
    import itertools

    width = len(gold[0])
    if width > 6:  # permutation search is factorial; cap it
        return False
    gold_sig = result_signature(gold, ordered=ordered)
    for order in itertools.permutations(range(width)):
        reordered = [[row[i] for i in order] for row in predicted]
        if result_signature(reordered, ordered=ordered) == gold_sig:
            return True
    return False


@dataclass
class ExampleResult:
    example: BenchmarkExample
    predicted_sql: str | None = None
    correct: bool = False
    executed: bool = False
    attempts: int = 0
    confidence: float = 0.0
    error: str | None = None
    duration_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.example.to_dict(),
            "predicted_sql": self.predicted_sql,
            "correct": self.correct,
            "executed": self.executed,
            "attempts": self.attempts,
            "confidence": round(self.confidence, 4),
            "error": self.error,
            "duration_seconds": round(self.duration_seconds, 3),
        }


def evaluate_execution(
    benchmark: Benchmark,
    *,
    db_ids: Sequence[str] | None = None,
    limit: int | None = None,
    settings: Settings | None = None,
    use_evidence: bool = True,
    ordered: bool = False,
    progress: ProgressFn | None = None,
) -> dict[str, Any]:
    """Run generated SQL against gold SQL and report execution accuracy.

    Requires a configured LLM. Databases are grouped so that each one is
    explored once and its schema knowledge reused for all its questions --
    which is the whole point of persistent memory, and is what keeps a
    benchmark run affordable.
    """
    settings = settings or get_settings()
    examples = benchmark.filter(db_ids=list(db_ids) if db_ids else None, limit=limit)
    if not examples:
        raise ValueError("No benchmark examples matched the given filters.")

    grouped: dict[str, list[BenchmarkExample]] = {}
    for example in examples:
        grouped.setdefault(example.db_id, []).append(example)

    memory = Memory(settings.memory_path)
    results: list[ExampleResult] = []
    done = 0

    for db_id, items in grouped.items():
        path = benchmark.database_path(db_id)
        if path is None:
            continue
        orchestrator = None
        try:
            orchestrator = Orchestrator(str(path), settings=settings, memory=memory)
            orchestrator.connect()

            for example in items:
                done += 1
                if progress:
                    progress(f"[{done}/{len(examples)}] {db_id}: {example.question[:60]}")

                started = time.monotonic()
                outcome = ExampleResult(example=example)
                try:
                    answer = orchestrator.ask(
                        example.question,
                        hint=example.evidence if use_evidence else "",
                        skip_drift_check=True,  # benchmark databases never change
                    )
                    outcome.predicted_sql = answer.sql
                    outcome.attempts = len(answer.attempts)
                    outcome.confidence = answer.confidence
                    outcome.executed = answer.succeeded
                    outcome.error = answer.error

                    if answer.succeeded and example.gold_sql:
                        gold = orchestrator.db.execute(
                            example.gold_sql,
                            row_limit=None,
                            timeout=settings.query_timeout,
                        )
                        if gold.ok:
                            predicted = orchestrator.db.execute(
                                answer.sql or "",
                                row_limit=None,
                                timeout=settings.query_timeout,
                            )
                            if predicted.ok:
                                outcome.correct = results_match(
                                    predicted.rows, gold.rows, ordered=ordered
                                )
                        else:
                            outcome.error = f"Gold SQL failed: {gold.error}"
                except Exception as err:
                    log.exception("Example failed")
                    outcome.error = f"{type(err).__name__}: {err}"
                outcome.duration_seconds = time.monotonic() - started
                results.append(outcome)
        finally:
            if orchestrator is not None:
                orchestrator.close()

    total = len(results)
    executed = sum(1 for r in results if r.executed)
    correct = sum(1 for r in results if r.correct)

    per_db: dict[str, dict[str, int]] = {}
    for r in results:
        entry = per_db.setdefault(r.example.db_id, {"total": 0, "executed": 0, "correct": 0})
        entry["total"] += 1
        entry["executed"] += int(r.executed)
        entry["correct"] += int(r.correct)

    return {
        "benchmark": benchmark.name,
        "total": total,
        "executable": executed,
        "correct": correct,
        "execution_accuracy": round(correct / total, 4) if total else 0.0,
        "executable_rate": round(executed / total, 4) if total else 0.0,
        "mean_attempts": round(_mean(r.attempts for r in results), 3),
        "self_corrected": sum(1 for r in results if r.attempts > 1),
        "total_duration_seconds": round(sum(r.duration_seconds for r in results), 2),
        "per_database": per_db,
        "examples": [r.to_dict() for r in results],
    }


def write_report(report: dict[str, Any], path: Path | str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path
