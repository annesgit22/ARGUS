"""The deterministic exploration agent.

This is the agent that lets ARGUS work against an undocumented database. It
runs in three phases:

1. **Catalog introspection** -- read whatever the database is willing to tell
   us: tables, columns, types, primary keys, unique indexes, declared foreign
   keys. On a well-documented PostgreSQL instance this is most of the answer.

2. **Column profiling** -- one aggregate query per table gathers row counts,
   null counts, distinct counts, min/max, and example values for every column.
   Large tables are profiled from a bounded sample.

3. **Relationship inference** -- for benchmarks like Spider and BIRD, and for
   real databases that never declared their constraints, the foreign keys have
   to be *discovered*. We do that with an inclusion-dependency search: a
   candidate ``child.col -> parent.col`` is scored on how completely the
   child's values are contained in the parent's, how unique the parent column
   is, whether the names agree, and whether the types are compatible.

Nothing in this module calls an LLM. Every number it produces is reproducible.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable, Iterable, Sequence

from sqlalchemy import inspect

from ..config import ExplorationSettings, get_settings
from ..db import Database, quote_identifier
from ..models import (
    ColumnProfile,
    EvidenceSource,
    Relationship,
    SchemaSnapshot,
    TableProfile,
)
from .naming import is_key_like, name_similarity, describe_name_evidence

log = logging.getLogger("argus.explorer")

ProgressFn = Callable[[str, float], None]

# Column-name families used for compatibility checks.
_TYPE_FAMILIES: dict[str, tuple[str, ...]] = {
    "integer": ("int", "serial", "bigint", "smallint", "tinyint", "mediumint", "int2", "int4", "int8"),
    "real": ("real", "float", "double", "numeric", "decimal", "money"),
    "text": ("char", "text", "clob", "string", "varchar", "nvarchar", "uuid", "enum", "citext"),
    "boolean": ("bool",),
    "datetime": ("timestamp", "datetime"),
    "date": ("date",),
    "time": ("time",),
    "blob": ("blob", "bytea", "binary", "image"),
}

# Families that may reference one another. Numeric<->text is allowed because
# benchmark schemas frequently store identifiers as text in one table and as
# integers in another; values are normalised before comparison.
_COMPATIBLE: dict[str, frozenset[str]] = {
    "integer": frozenset({"integer", "real", "text"}),
    "real": frozenset({"integer", "real", "text"}),
    "text": frozenset({"text", "integer", "real"}),
    "boolean": frozenset({"boolean"}),
    "datetime": frozenset({"datetime", "date", "text"}),
    "date": frozenset({"date", "datetime", "text"}),
    "time": frozenset({"time", "text"}),
    "blob": frozenset(),
    "unknown": frozenset({"unknown", "text", "integer", "real"}),
}


def type_family(data_type: str) -> str:
    """Map a dialect-specific type name onto a coarse family."""
    lowered = (data_type or "").lower()
    # Check the more specific families first: TIMESTAMP contains "time".
    for family in ("datetime", "date", "time", "boolean", "blob", "integer", "real", "text"):
        for marker in _TYPE_FAMILIES[family]:
            if marker in lowered:
                return family
    return "unknown"


def types_compatible(a: str, b: str) -> bool:
    return b in _COMPATIBLE.get(a, frozenset())


def type_compatibility_score(a: str, b: str) -> float:
    """1.0 for an exact family match, 0.6 for a permitted cross-family one."""
    if a == b:
        return 1.0
    return 0.6 if types_compatible(a, b) else 0.0


def normalize_value(value: Any) -> str | None:
    """Canonicalise a cell so values compare across storage types.

    ``1``, ``1.0``, and ``"1"`` all normalise to ``"1"``; blobs and empty
    strings normalise to ``None`` so they never contribute to an overlap.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        as_float = float(value)
        if as_float.is_integer():
            return str(int(as_float))
        return repr(round(as_float, 10))
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None

    text_value = str(value).strip()
    if not text_value:
        return None

    # Text that is really a number normalises to the numeric form, so that
    # "007" in one table matches 7 in another.
    try:
        as_float = float(text_value)
    except (TypeError, ValueError):
        return text_value.casefold()
    if as_float.is_integer() and abs(as_float) < 1e15:
        return str(int(as_float))
    return repr(round(as_float, 10))


@dataclass
class _ColumnSample:
    """Distinct values sampled from one column, plus whether that was complete."""

    values: frozenset[str]
    exhaustive: bool


def integer_density(values: frozenset[str]) -> float | None:
    """How densely a set of integer values fills its own range.

    Returns ``None`` when the values are not all integers. A surrogate key
    numbered 1..8 has density 1.0; a set of sparse account numbers has a
    density near zero.
    """
    if not values:
        return None
    try:
        numbers = [int(v) for v in values]
    except (TypeError, ValueError):
        return None
    span = max(numbers) - min(numbers) + 1
    if span <= 0:
        return None
    return min(1.0, len(numbers) / span)


def inclusion_evidence_factor(
    child_values: frozenset[str], parent_values: frozenset[str]
) -> float:
    """How much a high inclusion score is actually worth as evidence.

    This is the correction that stops the algorithm inventing relationships.
    If the parent column is a dense integer sequence -- 1, 2, 3, ... n, which
    is what every surrogate primary key looks like -- then *any* small set of
    integers in that range is fully "included" in it by arithmetic accident.
    Two unrelated tables that both number their rows from 1 will look like a
    perfect foreign key.

    Where the parent is a dense integer range, inclusion is discounted and the
    naming evidence has to carry the decision. Where the parent holds text
    codes, sparse identifiers, or UUIDs, a full inclusion really is strong
    evidence and is scored at face value.
    """
    parent_density = integer_density(parent_values)
    if parent_density is None:
        return 1.0  # non-integer domains do not overlap by accident
    if integer_density(child_values) is None:
        return 1.0
    if parent_density >= 0.85:
        return 0.5
    if parent_density >= 0.5:
        return 0.75
    return 1.0


class Explorer:
    """Deterministically derives a :class:`SchemaSnapshot` from a database."""

    def __init__(
        self,
        database: Database,
        settings: ExplorationSettings | None = None,
        *,
        use_declared: bool = True,
    ) -> None:
        """
        ``use_declared=False`` puts the explorer in *blind mode*: it ignores
        the foreign keys the catalog declares and derives everything from
        values and names alone. That is how discovery is benchmarked -- BIRD
        and Spider both ship declared keys, so hiding them turns the benchmark
        into ground truth instead of an answer sheet the explorer can read.
        """
        self.db = database
        self.settings = settings or get_settings().exploration
        self.use_declared = use_declared
        self._samples: dict[str, _ColumnSample] = {}

    # ----------------------------------------------------------------- public

    def explore(self, progress: ProgressFn | None = None) -> SchemaSnapshot:
        """Run the full three-phase exploration."""
        started = time.monotonic()
        self._samples.clear()

        def report(message: str, fraction: float) -> None:
            log.info("[%3d%%] %s", int(fraction * 100), message)
            if progress:
                progress(message, fraction)

        report("Reading the database catalog", 0.05)
        tables = self._introspect_tables()

        report(f"Profiling {len(tables)} table(s)", 0.20)
        total = max(1, len(tables))
        for index, table in enumerate(tables):
            self._profile_table(table)
            report(
                f"Profiled {table.name} ({table.row_count:,} rows)",
                0.20 + 0.45 * (index + 1) / total,
            )

        if self.use_declared:
            report("Reading declared foreign keys", 0.68)
            declared = self._declared_relationships(tables)
        else:
            report("Blind mode: ignoring declared foreign keys", 0.68)
            declared = []

        report("Searching for undeclared relationships", 0.72)
        inferred = self._infer_relationships(tables, declared, report)

        relationships = self._merge_relationships(declared, inferred)

        snapshot = SchemaSnapshot(
            database_id=self.db.database_id,
            dialect=self.db.dialect,
            tables=tables,
            relationships=relationships,
            duration_seconds=time.monotonic() - started,
        )
        snapshot.fingerprint = fingerprint_snapshot(snapshot)
        report(
            f"Exploration complete: {len(tables)} tables, "
            f"{len(relationships)} relationships",
            1.0,
        )
        return snapshot

    # -------------------------------------------------------------- phase one

    def _introspect_tables(self) -> list[TableProfile]:
        inspector = inspect(self.db.engine)
        schema = None
        if self.db.dialect.startswith("postgres"):
            schema = "public"

        names = sorted(inspector.get_table_names(schema=schema))
        try:
            names += sorted(inspector.get_view_names(schema=schema))
        except Exception:  # some dialects/permissions do not expose views
            pass

        tables: list[TableProfile] = []
        for name in names:
            if name.startswith("sqlite_"):
                continue
            try:
                columns = inspector.get_columns(name, schema=schema)
            except Exception as err:
                log.warning("Skipping table %s: %s", name, err)
                continue

            try:
                pk = inspector.get_pk_constraint(name, schema=schema) or {}
                pk_columns = list(pk.get("constrained_columns") or [])
            except Exception:
                pk_columns = []

            unique_sets = self._unique_constraint_sets(inspector, name, schema)
            single_unique = {cols[0].lower() for cols in unique_sets if len(cols) == 1}
            if len(pk_columns) == 1:
                single_unique.add(pk_columns[0].lower())

            profile = TableProfile(
                name=name,
                schema=schema,
                primary_key=pk_columns,
                unique_constraints=unique_sets,
            )
            pk_lower = {c.lower() for c in pk_columns}
            for col in columns:
                col_name = col["name"]
                profile.columns.append(
                    ColumnProfile(
                        table=name,
                        name=col_name,
                        data_type=str(col.get("type", "")),
                        nullable=bool(col.get("nullable", True)),
                        is_primary_key=col_name.lower() in pk_lower,
                        is_unique=col_name.lower() in single_unique,
                    )
                )
            tables.append(profile)
        return tables

    @staticmethod
    def _unique_constraint_sets(inspector, table: str, schema: str | None) -> list[list[str]]:
        """Collect single- and multi-column uniqueness from constraints and indexes."""
        found: list[list[str]] = []
        seen: set[tuple[str, ...]] = set()

        def add(cols: Iterable[str]) -> None:
            cleaned = [c for c in cols if c]
            if not cleaned:
                return
            key = tuple(sorted(c.lower() for c in cleaned))
            if key not in seen:
                seen.add(key)
                found.append(cleaned)

        try:
            for uc in inspector.get_unique_constraints(table, schema=schema) or []:
                add(uc.get("column_names") or [])
        except Exception:
            pass
        try:
            for idx in inspector.get_indexes(table, schema=schema) or []:
                if idx.get("unique"):
                    add(idx.get("column_names") or [])
        except Exception:
            pass
        return found

    # -------------------------------------------------------------- phase two

    def _profile_table(self, table: TableProfile) -> None:
        """Fill in statistics for every column of ``table``."""
        dialect = self.db.dialect
        qtable = quote_identifier(table.name, dialect)
        if table.schema:
            qtable = f"{quote_identifier(table.schema, dialect)}.{qtable}"

        row_count = self.db.scalar(f"SELECT COUNT(*) FROM {qtable}", default=0)
        table.row_count = int(row_count or 0)

        if table.row_count == 0 or not table.columns:
            for col in table.columns:
                col.row_count = table.row_count
            table.fingerprint = fingerprint_table(table)
            return

        limit = self.settings.full_scan_row_limit
        sampled = table.row_count > limit
        source = f"(SELECT * FROM {qtable} LIMIT {limit}) AS argus_sample" if sampled else qtable
        effective_rows = min(table.row_count, limit) if sampled else table.row_count

        # One aggregate query per batch of columns keeps the round-trip count
        # proportional to the number of tables, not the number of columns.
        for batch in _batched(table.columns, 24):
            selects: list[str] = ["COUNT(*)"]
            layout: list[tuple[ColumnProfile, bool]] = []
            for col in batch:
                qcol = quote_identifier(col.name, dialect)
                wants_extrema = type_family(col.data_type) != "blob"
                selects.append(f"COUNT({qcol})")
                selects.append(f"COUNT(DISTINCT {qcol})")
                if wants_extrema:
                    selects.append(f"MIN({qcol})")
                    selects.append(f"MAX({qcol})")
                layout.append((col, wants_extrema))

            sql = f"SELECT {', '.join(selects)} FROM {source}"
            result = self.db.execute(sql, row_limit=1)
            if not result.ok or not result.rows:
                log.warning(
                    "Aggregate profiling failed for %s (%s); falling back to per-column",
                    table.name,
                    result.error,
                )
                for col, _ in layout:
                    self._profile_column_individually(col, source, effective_rows, sampled)
                continue

            row = result.rows[0]
            cursor = 1  # index 0 is COUNT(*)
            for col, wants_extrema in layout:
                non_null = int(row[cursor] or 0)
                distinct = int(row[cursor + 1] or 0)
                cursor += 2
                minimum = maximum = None
                if wants_extrema:
                    minimum, maximum = row[cursor], row[cursor + 1]
                    cursor += 2

                col.row_count = effective_rows
                col.null_count = max(0, effective_rows - non_null)
                col.distinct_count = distinct
                col.distinct_is_exact = not sampled
                col.min_value = None if minimum is None else str(minimum)[:120]
                col.max_value = None if maximum is None else str(maximum)[:120]

        self._collect_example_values(table, source)
        table.fingerprint = fingerprint_table(table)

    def _profile_column_individually(
        self, col: ColumnProfile, source: str, rows: int, sampled: bool
    ) -> None:
        qcol = quote_identifier(col.name, self.db.dialect)
        result = self.db.execute(
            f"SELECT COUNT({qcol}), COUNT(DISTINCT {qcol}) FROM {source}", row_limit=1
        )
        col.row_count = rows
        col.distinct_is_exact = not sampled
        if result.ok and result.rows:
            non_null = int(result.rows[0][0] or 0)
            col.null_count = max(0, rows - non_null)
            col.distinct_count = int(result.rows[0][1] or 0)

    def _collect_example_values(self, table: TableProfile, source: str) -> None:
        """Pull a handful of real rows so users and the LLM can see the data."""
        count = self.settings.example_value_count
        if count <= 0:
            return
        dialect = self.db.dialect
        columns = [
            c for c in table.columns if type_family(c.data_type) != "blob"
        ]
        if not columns:
            return
        select = ", ".join(quote_identifier(c.name, dialect) for c in columns)
        result = self.db.execute(f"SELECT {select} FROM {source} LIMIT {count}", row_limit=count)
        if not result.ok:
            return
        for position, col in enumerate(columns):
            values: list[str] = []
            for row in result.rows:
                if position >= len(row):
                    continue
                value = row[position]
                if value is None:
                    continue
                rendered = str(value)
                if len(rendered) > 80:
                    rendered = rendered[:77] + "..."
                if rendered not in values:
                    values.append(rendered)
            col.example_values = values

    # ------------------------------------------------------------ phase three

    def _declared_relationships(self, tables: Sequence[TableProfile]) -> list[Relationship]:
        """Read foreign keys the database already documents."""
        inspector = inspect(self.db.engine)
        schema = "public" if self.db.dialect.startswith("postgres") else None
        by_name = {t.name.lower(): t for t in tables}
        found: list[Relationship] = []

        for table in tables:
            try:
                fks = inspector.get_foreign_keys(table.name, schema=schema) or []
            except Exception as err:
                log.warning("Could not read foreign keys for %s: %s", table.name, err)
                continue

            for fk in fks:
                parent_name = fk.get("referred_table")
                if not parent_name:
                    continue
                parent = by_name.get(str(parent_name).lower())
                child_cols = fk.get("constrained_columns") or []
                parent_cols = fk.get("referred_columns") or []
                if not child_cols or len(child_cols) != len(parent_cols):
                    continue

                for child_col, parent_col in zip(child_cols, parent_cols):
                    resolved_parent = parent.name if parent else str(parent_name)
                    found.append(
                        Relationship(
                            child_table=table.name,
                            child_column=child_col,
                            parent_table=resolved_parent,
                            parent_column=parent_col,
                            confidence=0.99,
                            sources=[EvidenceSource.DECLARED],
                            notes="Declared in the database catalog.",
                        )
                    )
        return found

    def _infer_relationships(
        self,
        tables: Sequence[TableProfile],
        declared: Sequence[Relationship],
        report: ProgressFn,
    ) -> list[Relationship]:
        """Discover undeclared foreign keys by inclusion-dependency search."""
        already = {(r.child_table.lower(), r.child_column.lower()) for r in declared}

        parents = self._parent_candidates(tables)
        if not parents:
            return []

        # Build the candidate pair list before touching the database, so we
        # only sample columns that actually take part in a candidate.
        pairs: list[tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float]] = []
        for child_table in tables:
            for child_col in child_table.columns:
                if (child_table.name.lower(), child_col.name.lower()) in already:
                    continue
                if not self._is_child_candidate(child_table, child_col):
                    continue
                child_family = type_family(child_col.data_type)

                for parent_table, parent_col in parents:
                    if (
                        parent_table.name.lower() == child_table.name.lower()
                        and parent_col.name.lower() == child_col.name.lower()
                    ):
                        continue
                    parent_family = type_family(parent_col.data_type)
                    type_score = type_compatibility_score(child_family, parent_family)
                    if type_score == 0.0:
                        continue
                    # A child column can never be contained in a strictly
                    # smaller parent domain.
                    if child_col.distinct_count > parent_col.distinct_count > 0:
                        continue

                    name_score = name_similarity(
                        child_table.name, child_col.name, parent_table.name, parent_col.name
                    )
                    # Pairs with no naming signal at all are only worth testing
                    # when the child column looks like a key.
                    if name_score < 0.2 and not is_key_like(child_col.name):
                        continue

                    pairs.append(
                        (child_table, child_col, parent_table, parent_col, name_score, type_score)
                    )

        if not pairs:
            return []

        needed = {p[1].qualified_name for p in pairs} | {p[3].qualified_name for p in pairs}
        report(f"Sampling {len(needed)} column(s) for value overlap", 0.78)
        column_index = {c.qualified_name: (t, c) for t in tables for c in t.columns}
        for qualified in sorted(needed):
            entry = column_index.get(qualified)
            if entry is not None:
                self._sample_column(*entry)

        report(f"Scoring {len(pairs)} candidate relationship(s)", 0.90)
        best: dict[tuple[str, str], Relationship] = {}

        for child_table, child_col, parent_table, parent_col, name_score, type_score in pairs:
            child_sample = self._samples.get(child_col.qualified_name)
            parent_sample = self._samples.get(parent_col.qualified_name)
            if not child_sample or not parent_sample:
                continue
            if not child_sample.values or not parent_sample.values:
                continue
            if len(child_sample.values) < self.settings.min_child_distinct:
                continue

            matched = len(child_sample.values & parent_sample.values)
            inclusion = matched / len(child_sample.values)
            if inclusion < self.settings.min_inclusion:
                continue

            uniqueness = parent_col.distinct_fraction or 1.0
            evidence_factor = inclusion_evidence_factor(
                child_sample.values, parent_sample.values
            )
            confidence = (
                0.45 * (inclusion * evidence_factor)
                + 0.42 * name_score
                + 0.08 * min(1.0, uniqueness)
                + 0.05 * type_score
            )

            # A column that is its own table's surrogate primary key was
            # generated by that table, not borrowed from another one. The
            # exception is a 1:1 extension table, where the names agree
            # exactly (user_profiles.user_id -> users.user_id).
            child_is_surrogate_pk = (
                child_col.is_primary_key and len(child_table.primary_key) == 1
            )
            if child_is_surrogate_pk and name_score < 0.8:
                confidence *= 0.45

            # A two-value child column is contained in almost any domain.
            if len(child_sample.values) < 3 and len(parent_sample.values) > 20:
                confidence *= 0.6

            sampled = not (child_sample.exhaustive and parent_sample.exhaustive)
            if sampled:
                confidence *= 0.95

            if child_table.name.lower() == parent_table.name.lower():
                # Self-references are real (manager_id) but rarer.
                confidence *= 0.90 if name_score >= 0.8 else 0.70

            confidence = round(min(0.98, confidence), 4)
            if confidence < self.settings.min_fk_confidence:
                continue

            sources = [EvidenceSource.VALUE_OVERLAP]
            if name_score >= 0.8:
                sources.append(EvidenceSource.NAME_MATCH)
            if parent_col.is_primary_key or parent_col.is_unique:
                sources.append(EvidenceSource.UNIQUENESS)

            candidate = Relationship(
                child_table=child_table.name,
                child_column=child_col.name,
                parent_table=parent_table.name,
                parent_column=parent_col.name,
                confidence=confidence,
                sources=sources,
                inclusion=inclusion,
                parent_uniqueness=uniqueness,
                name_similarity=name_score,
                sampled=sampled,
                notes=(
                    f"{matched}/{len(child_sample.values)} distinct child values "
                    f"({inclusion:.0%}) appear in {parent_col.qualified_name}; "
                    + describe_name_evidence(
                        child_table.name, child_col.name, parent_table.name, parent_col.name
                    )
                    + (
                        "; overlap discounted because the parent is a dense "
                        "integer sequence"
                        if evidence_factor < 1.0
                        else ""
                    )
                    + "."
                ),
            )

            key = (child_table.name.lower(), child_col.name.lower())
            incumbent = best.get(key)
            if incumbent is None or candidate.confidence > incumbent.confidence:
                best[key] = candidate

        return self._drop_weaker_directions(best.values())

    @staticmethod
    def _drop_weaker_directions(candidates: Iterable[Relationship]) -> list[Relationship]:
        """Keep only one direction when A.x -> B.y and B.y -> A.x both survive."""
        by_pair: dict[frozenset[str], Relationship] = {}
        for rel in candidates:
            pair = frozenset(
                {
                    f"{rel.child_table.lower()}.{rel.child_column.lower()}",
                    f"{rel.parent_table.lower()}.{rel.parent_column.lower()}",
                }
            )
            incumbent = by_pair.get(pair)
            if incumbent is None or rel.confidence > incumbent.confidence:
                by_pair[pair] = rel
        return sorted(by_pair.values(), key=lambda r: (-r.confidence, r.key))

    def _parent_candidates(
        self, tables: Sequence[TableProfile]
    ) -> list[tuple[TableProfile, ColumnProfile]]:
        """Columns that could sit on the *referenced* side of a foreign key.

        A parent column must be effectively unique: either declared unique / a
        single-column primary key, or measured to have one distinct value per
        non-null row.
        """
        candidates: list[tuple[TableProfile, ColumnProfile]] = []
        for table in tables:
            single_pk = len(table.primary_key) == 1
            for col in table.columns:
                if type_family(col.data_type) == "blob":
                    continue
                if col.distinct_count <= 1:
                    continue
                declared_unique = col.is_unique or (single_pk and col.is_primary_key)
                measured_unique = (
                    col.distinct_is_exact
                    and col.distinct_count > 0
                    and col.distinct_count == (col.row_count - col.null_count)
                )
                if declared_unique or measured_unique:
                    candidates.append((table, col))
        return candidates

    def _is_child_candidate(self, table: TableProfile, col: ColumnProfile) -> bool:
        if type_family(col.data_type) == "blob":
            return False
        if col.row_count == 0:
            return False
        non_null = col.row_count - col.null_count
        if non_null == 0:
            return False
        if col.distinct_count < self.settings.min_child_distinct:
            return False
        # A column that is almost entirely null carries too little evidence.
        if col.null_fraction > 0.98:
            return False
        return True

    def _sample_column(self, table: TableProfile, col: ColumnProfile) -> None:
        """Fetch distinct values for one column, capped by configuration."""
        if col.qualified_name in self._samples:
            return

        dialect = self.db.dialect
        qtable = quote_identifier(table.name, dialect)
        if table.schema:
            qtable = f"{quote_identifier(table.schema, dialect)}.{qtable}"
        qcol = quote_identifier(col.name, dialect)
        cap = self.settings.distinct_sample_limit

        result = self.db.execute(
            f"SELECT DISTINCT {qcol} FROM {qtable} "
            f"WHERE {qcol} IS NOT NULL LIMIT {cap + 1}",
            row_limit=cap + 1,
        )
        if not result.ok:
            log.debug("Could not sample %s: %s", col.qualified_name, result.error)
            self._samples[col.qualified_name] = _ColumnSample(frozenset(), True)
            return

        exhaustive = len(result.rows) <= cap
        values = {normalize_value(row[0]) for row in result.rows[:cap]}
        values.discard(None)
        self._samples[col.qualified_name] = _ColumnSample(
            frozenset(values),  # type: ignore[arg-type]
            exhaustive,
        )

    # ------------------------------------------------------------------ merge

    @staticmethod
    def _merge_relationships(
        declared: Sequence[Relationship], inferred: Sequence[Relationship]
    ) -> list[Relationship]:
        """Declared relationships always win over inferred ones."""
        merged: dict[str, Relationship] = {}
        for rel in declared:
            merged[rel.key.lower()] = rel
        claimed = {(r.child_table.lower(), r.child_column.lower()) for r in declared}
        for rel in inferred:
            if (rel.child_table.lower(), rel.child_column.lower()) in claimed:
                continue
            merged.setdefault(rel.key.lower(), rel)
        return sorted(merged.values(), key=lambda r: (-r.confidence, r.key))


# --------------------------------------------------------------- fingerprints


def _canonical_column(col: ColumnProfile) -> str:
    return "|".join(
        [
            col.name.lower(),
            type_family(col.data_type),
            (col.data_type or "").lower(),
            "null" if col.nullable else "notnull",
            "pk" if col.is_primary_key else "-",
            "uq" if col.is_unique else "-",
        ]
    )


def fingerprint_table(table: TableProfile) -> str:
    """A hash over a table's *structure* only -- never its row contents.

    Row counts are deliberately excluded so that ordinary inserts do not read
    as schema drift.
    """
    parts = [table.qualified_name.lower()]
    parts.extend(sorted(_canonical_column(c) for c in table.columns))
    parts.append("pk:" + ",".join(sorted(c.lower() for c in table.primary_key)))
    for unique in sorted(tuple(sorted(u)) for u in table.unique_constraints):
        parts.append("uq:" + ",".join(c.lower() for c in unique))
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()
    return digest[:32]


def fingerprint_snapshot(snapshot: SchemaSnapshot) -> str:
    """A hash over the whole schema, built from per-table fingerprints."""
    parts = [
        f"{t.qualified_name.lower()}={t.fingerprint or fingerprint_table(t)}"
        for t in sorted(snapshot.tables, key=lambda t: t.qualified_name.lower())
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]


def _batched(items: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]
