"""Typed representations of everything ARGUS learns about a database.

These dataclasses are the contract between the deterministic agents, the
persistent memory, the retriever, and the UI. They are all JSON-serialisable.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class HypothesisKind(str, Enum):
    """The categories of belief ARGUS maintains about a schema."""

    PRIMARY_KEY = "primary_key"
    FOREIGN_KEY = "foreign_key"
    COLUMN_ROLE = "column_role"
    VALUE_DOMAIN = "value_domain"
    JOIN_PATH = "join_path"


class HypothesisStatus(str, Enum):
    """Lifecycle of a hypothesis.

    PROPOSED  - inferred from evidence, never yet exercised by a query.
    CONFIRMED - a query that relied on it executed successfully.
    REFUTED   - a query that relied on it failed in a way that implicates it.
    STALE     - the schema changed underneath it; it must be re-derived.
    """

    PROPOSED = "proposed"
    CONFIRMED = "confirmed"
    REFUTED = "refuted"
    STALE = "stale"


class EvidenceSource(str, Enum):
    """How a piece of knowledge was obtained. Declared beats inferred."""

    DECLARED = "declared"          # read straight from the database catalog
    INDEX = "index"                # implied by a unique index
    NAME_MATCH = "name_match"      # naming convention
    VALUE_OVERLAP = "value_overlap"  # sampled value inclusion
    UNIQUENESS = "uniqueness"      # verified distinct-count == row-count
    EXECUTION = "execution"        # a query using it succeeded / failed


@dataclass
class ColumnProfile:
    """Deterministic statistics for one column."""

    table: str
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool = False
    is_unique: bool = False
    row_count: int = 0
    null_count: int = 0
    distinct_count: int = 0
    distinct_is_exact: bool = True
    min_value: str | None = None
    max_value: str | None = None
    example_values: list[str] = field(default_factory=list)

    @property
    def qualified_name(self) -> str:
        return f"{self.table}.{self.name}"

    @property
    def null_fraction(self) -> float:
        if self.row_count == 0:
            return 0.0
        return self.null_count / self.row_count

    @property
    def distinct_fraction(self) -> float:
        non_null = self.row_count - self.null_count
        if non_null <= 0:
            return 0.0
        return min(1.0, self.distinct_count / non_null)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["null_fraction"] = round(self.null_fraction, 4)
        data["distinct_fraction"] = round(self.distinct_fraction, 4)
        return data


@dataclass
class TableProfile:
    """Deterministic description of one table."""

    name: str
    schema: str | None = None
    row_count: int = 0
    columns: list[ColumnProfile] = field(default_factory=list)
    primary_key: list[str] = field(default_factory=list)
    unique_constraints: list[list[str]] = field(default_factory=list)
    fingerprint: str = ""
    # A view holds no data of its own: every column it copies from a base
    # table is trivially "included" in that table, so views are profiled and
    # retrievable but never take part in relationship inference.
    is_view: bool = False

    @property
    def qualified_name(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name

    def column(self, name: str) -> ColumnProfile | None:
        lowered = name.lower()
        for col in self.columns:
            if col.name.lower() == lowered:
                return col
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "schema": self.schema,
            "qualified_name": self.qualified_name,
            "row_count": self.row_count,
            "primary_key": self.primary_key,
            "unique_constraints": self.unique_constraints,
            "fingerprint": self.fingerprint,
            "is_view": self.is_view,
            "columns": [c.to_dict() for c in self.columns],
        }


@dataclass
class Relationship:
    """A believed foreign-key relationship: child.column -> parent.column."""

    child_table: str
    child_column: str
    parent_table: str
    parent_column: str
    confidence: float
    sources: list[EvidenceSource] = field(default_factory=list)
    inclusion: float | None = None
    parent_uniqueness: float | None = None
    name_similarity: float | None = None
    sampled: bool = False
    notes: str = ""
    #: How to write the join when a plain ``=`` would miss matches, e.g. keys
    #: that agree only after case folding. Shown to the SQL generator.
    join_hint: str = ""

    @property
    def key(self) -> str:
        return (
            f"{self.child_table}.{self.child_column}"
            f"->{self.parent_table}.{self.parent_column}"
        )

    @property
    def declared(self) -> bool:
        return EvidenceSource.DECLARED in self.sources

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "child_table": self.child_table,
            "child_column": self.child_column,
            "parent_table": self.parent_table,
            "parent_column": self.parent_column,
            "confidence": round(self.confidence, 4),
            "declared": self.declared,
            "sources": [s.value for s in self.sources],
            "inclusion": None if self.inclusion is None else round(self.inclusion, 4),
            "parent_uniqueness": (
                None if self.parent_uniqueness is None else round(self.parent_uniqueness, 4)
            ),
            "name_similarity": (
                None if self.name_similarity is None else round(self.name_similarity, 4)
            ),
            "sampled": self.sampled,
            "notes": self.notes,
            "join_hint": self.join_hint,
        }


@dataclass
class SchemaSnapshot:
    """Everything the explorer learned in a single pass over a database."""

    database_id: str
    dialect: str
    tables: list[TableProfile] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    fingerprint: str = ""
    explored_at: str = field(default_factory=utcnow)
    duration_seconds: float = 0.0

    def table(self, name: str) -> TableProfile | None:
        lowered = name.lower()
        for tbl in self.tables:
            if tbl.name.lower() == lowered or tbl.qualified_name.lower() == lowered:
                return tbl
        return None

    @property
    def table_names(self) -> list[str]:
        return [t.name for t in self.tables]

    @property
    def column_count(self) -> int:
        return sum(len(t.columns) for t in self.tables)

    def to_dict(self) -> dict[str, Any]:
        return {
            "database_id": self.database_id,
            "dialect": self.dialect,
            "fingerprint": self.fingerprint,
            "explored_at": self.explored_at,
            "duration_seconds": round(self.duration_seconds, 3),
            "table_count": len(self.tables),
            "column_count": self.column_count,
            "relationship_count": len(self.relationships),
            "tables": [t.to_dict() for t in self.tables],
            "relationships": [r.to_dict() for r in self.relationships],
        }


@dataclass
class Hypothesis:
    """A single testable belief about the schema, held in persistent memory."""

    database_id: str
    kind: HypothesisKind
    subject: str
    statement: dict[str, Any]
    confidence: float
    status: HypothesisStatus = HypothesisStatus.PROPOSED
    evidence: list[str] = field(default_factory=list)
    confirmations: int = 0
    refutations: int = 0
    created_at: str = field(default_factory=utcnow)
    updated_at: str = field(default_factory=utcnow)
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "database_id": self.database_id,
            "kind": self.kind.value,
            "subject": self.subject,
            "statement": self.statement,
            "confidence": round(self.confidence, 4),
            "status": self.status.value,
            "evidence": self.evidence,
            "confirmations": self.confirmations,
            "refutations": self.refutations,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Hypothesis":
        return cls(
            id=row["id"],
            database_id=row["database_id"],
            kind=HypothesisKind(row["kind"]),
            subject=row["subject"],
            statement=json.loads(row["statement"]),
            confidence=row["confidence"],
            status=HypothesisStatus(row["status"]),
            evidence=json.loads(row["evidence"]),
            confirmations=row["confirmations"],
            refutations=row["refutations"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass
class DriftReport:
    """The difference between two fingerprints of the same database."""

    database_id: str
    changed: bool = False
    previous_fingerprint: str | None = None
    current_fingerprint: str | None = None
    added_tables: list[str] = field(default_factory=list)
    dropped_tables: list[str] = field(default_factory=list)
    added_columns: list[str] = field(default_factory=list)
    dropped_columns: list[str] = field(default_factory=list)
    changed_columns: list[dict[str, Any]] = field(default_factory=list)
    invalidated_hypotheses: list[int] = field(default_factory=list)
    checked_at: str = field(default_factory=utcnow)

    @property
    def summary(self) -> str:
        if not self.changed:
            return "No schema drift detected."
        parts = []
        if self.added_tables:
            parts.append(f"{len(self.added_tables)} table(s) added")
        if self.dropped_tables:
            parts.append(f"{len(self.dropped_tables)} table(s) dropped")
        if self.added_columns:
            parts.append(f"{len(self.added_columns)} column(s) added")
        if self.dropped_columns:
            parts.append(f"{len(self.dropped_columns)} column(s) dropped")
        if self.changed_columns:
            parts.append(f"{len(self.changed_columns)} column(s) altered")
        return "Schema drift detected: " + ", ".join(parts) + "."

    def to_dict(self) -> dict[str, Any]:
        return {
            "database_id": self.database_id,
            "changed": self.changed,
            "summary": self.summary,
            "previous_fingerprint": self.previous_fingerprint,
            "current_fingerprint": self.current_fingerprint,
            "added_tables": self.added_tables,
            "dropped_tables": self.dropped_tables,
            "added_columns": self.added_columns,
            "dropped_columns": self.dropped_columns,
            "changed_columns": self.changed_columns,
            "invalidated_hypotheses": self.invalidated_hypotheses,
            "checked_at": self.checked_at,
        }


@dataclass
class JoinPath:
    """An ordered chain of joins connecting two tables."""

    tables: list[str]
    edges: list[Relationship]
    confidence: float

    def describe(self) -> str:
        if not self.edges:
            return " ".join(self.tables)
        parts = [self.tables[0]]
        for edge, nxt in zip(self.edges, self.tables[1:]):
            parts.append(f"--[{edge.child_column} = {edge.parent_column}]--> {nxt}")
        return " ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tables": self.tables,
            "confidence": round(self.confidence, 4),
            "description": self.describe(),
            "edges": [e.to_dict() for e in self.edges],
        }


@dataclass
class RetrievedContext:
    """The slice of schema chosen for one natural-language question."""

    question: str
    tables: list[TableProfile]
    relationships: list[Relationship]
    join_paths: list[JoinPath] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)
    seed_tables: list[str] = field(default_factory=list)
    expanded_tables: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "tables": [t.name for t in self.tables],
            "seed_tables": self.seed_tables,
            "expanded_tables": self.expanded_tables,
            "scores": {k: round(v, 4) for k, v in self.scores.items()},
            "relationships": [r.to_dict() for r in self.relationships],
            "join_paths": [p.to_dict() for p in self.join_paths],
        }
