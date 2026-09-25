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
from .naming import KEY_TOKENS, is_key_like, name_similarity, describe_name_evidence, normalize_tokens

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
    return evidence_factor_for_density(child_values, integer_density(parent_values))


def evidence_factor_for_density(
    child_values: frozenset[str], parent_density: float | None
) -> float:
    """:func:`inclusion_evidence_factor` given an already-known parent density,
    for parents too large to hold in memory."""
    if parent_density is None:
        return 1.0  # non-integer domains do not overlap by accident
    if integer_density(child_values) is None:
        return 1.0
    if parent_density >= 0.85:
        return 0.5
    if parent_density >= 0.5:
        return 0.75
    return 1.0


def owns_column(table_name: str, column_name: str) -> bool:
    """True when a key column is named after its own table (customers.customer_id)."""
    tokens = normalize_tokens(column_name)
    if tokens and tokens[-1] in KEY_TOKENS:
        tokens = tokens[:-1]
    return bool(tokens) and tokens == normalize_tokens(table_name)


def catalog_schema(database: Database, inspector: Any = None) -> str | None:
    """The schema ARGUS reads on this database: ``None`` except on PostgreSQL.

    The connection's current schema follows search_path, so
    "?options=-csearch_path=..." in the URL selects the schema. Exploration
    and drift detection must agree on it, since it is part of every table's
    qualified name and therefore of its fingerprint.
    """
    if not database.dialect.startswith("postgres"):
        return None
    inspector = inspector if inspector is not None else inspect(database.engine)
    return inspector.default_schema_name or "public"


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

    def refresh(
        self,
        previous: SchemaSnapshot,
        changed: Iterable[str],
        progress: ProgressFn | None = None,
    ) -> SchemaSnapshot:
        """Re-explore only ``changed`` tables, reusing ``previous`` for the rest.

        ``changed`` holds qualified names of tables that were added, dropped,
        or altered. Each one that still exists is introspected and profiled
        afresh; the others keep their stored profiles. Declared foreign keys
        are re-read in full (catalog only); inferred ones are kept unless they
        touch a changed table, and inference re-runs only for candidate pairs
        with a changed table on either side.
        """
        started = time.monotonic()
        self._samples.clear()

        def report(message: str, fraction: float) -> None:
            log.info("[%3d%%] %s", int(fraction * 100), message)
            if progress:
                progress(message, fraction)

        changed_q = {c.lower() for c in changed}
        affected = {c.rsplit(".", 1)[-1] for c in changed_q}

        report(f"Re-reading {len(affected)} changed table(s)", 0.1)
        fresh = {t.qualified_name.lower(): t for t in self._introspect_tables(only=affected)}
        for index, table in enumerate(fresh.values()):
            self._profile_table(table)
            report(
                f"Profiled {table.name} ({table.row_count:,} rows)",
                0.1 + 0.5 * (index + 1) / max(1, len(fresh)),
            )

        # Keep the stored order; replace changed tables in place, drop the
        # dropped ones, and append new ones.
        tables: list[TableProfile] = []
        for table in previous.tables:
            key = table.qualified_name.lower()
            if key not in changed_q:
                tables.append(table)
            elif key in fresh:
                tables.append(fresh.pop(key))
        tables.extend(fresh.values())

        if self.use_declared:
            report("Reading declared foreign keys", 0.65)
            declared = self._declared_relationships(tables)
        else:
            declared = []

        existing = {t.name.lower() for t in tables}
        kept = [
            r
            for r in previous.relationships
            if not r.declared
            and r.child_table.lower() not in affected
            and r.parent_table.lower() not in affected
            and r.child_table.lower() in existing
            and r.parent_table.lower() in existing
        ]
        report("Re-inferring relationships around the changed tables", 0.7)
        inferred = self._infer_relationships(tables, declared, report, focus=affected)
        relationships = self._merge_relationships(
            declared, self._drop_weaker_directions([*kept, *inferred])
        )

        snapshot = SchemaSnapshot(
            database_id=self.db.database_id,
            dialect=self.db.dialect,
            tables=tables,
            relationships=relationships,
            duration_seconds=time.monotonic() - started,
        )
        snapshot.fingerprint = fingerprint_snapshot(snapshot)
        report(
            f"Refresh complete: {len(tables)} tables, {len(relationships)} relationships",
            1.0,
        )
        return snapshot

    # -------------------------------------------------------------- phase one

    def _introspect_tables(self, only: Iterable[str] | None = None) -> list[TableProfile]:
        inspector = inspect(self.db.engine)
        schema = catalog_schema(self.db, inspector)
        wanted = None if only is None else {n.lower() for n in only}

        names = sorted(inspector.get_table_names(schema=schema))
        try:
            names += sorted(inspector.get_view_names(schema=schema))
        except Exception:  # some dialects/permissions do not expose views
            pass

        tables: list[TableProfile] = []
        for name in names:
            if name.startswith("sqlite_"):
                continue
            if wanted is not None and name.lower() not in wanted:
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
        schema = catalog_schema(self.db, inspector)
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
        focus: set[str] | None = None,
    ) -> list[Relationship]:
        """Discover undeclared foreign keys by inclusion-dependency search.

        With ``focus`` (lower-case table names), only candidate pairs that
        have a focus table on the child or parent side are considered.
        """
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
                        focus is not None
                        and child_table.name.lower() not in focus
                        and parent_table.name.lower() not in focus
                    ):
                        continue
                    if (
                        parent_table.name.lower() == child_table.name.lower()
                        and parent_col.name.lower() == child_col.name.lower()
                    ):
                        continue
                    parent_family = type_family(parent_col.data_type)
                    type_score = type_compatibility_score(child_family, parent_family)
                    if type_score == 0.0:
                        continue
                    # A child column cannot reach min_inclusion against a
                    # much smaller parent domain. Only prune on exact counts,
                    # and leave room for orphaned child values.
                    if (
                        child_col.distinct_is_exact
                        and parent_col.distinct_is_exact
                        and parent_col.distinct_count > 0
                        and child_col.distinct_count * self.settings.min_inclusion
                        > parent_col.distinct_count
                    ):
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

        # Parents first: a column that is both parent and child keeps the
        # larger parent sample, which serves the child side as well.
        report("Sampling columns for value overlap", 0.78)
        for _, _, parent_table, parent_col, _, _ in pairs:
            self._sample_parent(parent_table, parent_col)
        for child_table, child_col, *_ in pairs:
            self._sample_column(child_table, child_col, self._sample_cap(child_table))

        # Group by child column: only the best parent per child is kept, which
        # lets the (expensive) in-database checks stop early.
        by_child: dict[str, list[tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float]]] = {}
        for pair in pairs:
            by_child.setdefault(pair[1].qualified_name, []).append(pair)

        report(f"Scoring {len(pairs)} candidate relationship(s)", 0.85)
        best: dict[tuple[str, str], Relationship] = {}
        db_checks = 0

        for index, group in enumerate(by_child.values()):
            child_table, child_col = group[0][0], group[0][1]
            child_sample = self._samples.get(child_col.qualified_name)
            if not child_sample or not child_sample.values:
                continue
            if len(child_sample.values) < self.settings.min_child_distinct:
                continue

            # Parents held in full are scored in memory; the rest need the
            # database and are tried in order of their best possible score.
            pending: list[tuple[float, tuple]] = []
            for pair in group:
                parent_sample = self._samples.get(pair[3].qualified_name)
                if parent_sample is None:
                    continue
                if parent_sample.exhaustive:
                    if not parent_sample.values:
                        continue
                    matched = len(child_sample.values & parent_sample.values)
                    self._keep_best(
                        best, pair, child_sample, matched, len(child_sample.values),
                        self._parent_density(pair[3], parent_sample), not child_sample.exhaustive,
                    )
                else:
                    density = self._parent_density(pair[3], parent_sample)
                    upper = self._score(pair, child_sample, 1.0, density, not child_sample.exhaustive)
                    if upper is not None:
                        pending.append((upper, pair))

            pending.sort(key=lambda item: -item[0])
            key = (child_table.name.lower(), child_col.name.lower())
            for upper, pair in pending[: self.settings.max_db_checks_per_column]:
                incumbent = best.get(key)
                if incumbent is not None and incumbent.confidence >= upper:
                    break
                counts = self._db_inclusion(pair, self._sample_cap(child_table))
                db_checks += 1
                if counts is None:
                    continue
                total, matched = counts
                self._keep_best(
                    best, pair, child_sample, matched, total,
                    self._parent_density(pair[3], self._samples[pair[3].qualified_name]),
                    not child_sample.exhaustive,
                )

            if index % 25 == 0:
                report(
                    f"Scored {index + 1}/{len(by_child)} column(s) "
                    f"({db_checks} in-database check(s))",
                    0.85 + 0.10 * (index + 1) / len(by_child),
                )

        log.info("Relationship inference ran %d in-database inclusion check(s)", db_checks)
        return self._drop_weaker_directions(best.values())

    def _score(
        self,
        pair: tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float],
        child_sample: _ColumnSample,
        inclusion: float,
        parent_density: float | None,
        sampled: bool,
    ) -> float | None:
        """Confidence for one candidate, or ``None`` when it falls below the bar."""
        child_table, child_col, parent_table, parent_col, name_score, type_score = pair
        if inclusion < self.settings.min_inclusion:
            return None

        uniqueness = parent_col.distinct_fraction or 1.0
        evidence_factor = evidence_factor_for_density(child_sample.values, parent_density)
        confidence = (
            0.45 * (inclusion * evidence_factor)
            + 0.42 * name_score
            + 0.08 * min(1.0, uniqueness)
            + 0.05 * type_score
        )

        # A column that is its own table's surrogate primary key was
        # generated by that table, not borrowed from another one. The
        # exception is a 1:1 extension table, where the names agree
        # exactly (user_profiles.user_id -> users.user_id). Without declared
        # keys, a unique column called "id" or named after its own table
        # (customers.customer_id) is taken to be that surrogate key.
        child_is_surrogate_pk = (
            child_col.is_primary_key and len(child_table.primary_key) == 1
        ) or (
            not child_table.primary_key
            and child_col.distinct_fraction >= 1.0
            and (
                normalize_tokens(child_col.name) == ("id",)
                or owns_column(child_table.name, child_col.name)
            )
        )
        if child_is_surrogate_pk and name_score < 0.8:
            confidence *= 0.45

        # A two-value child column is contained in almost any domain.
        if len(child_sample.values) < 3 and parent_col.distinct_count > 20:
            confidence *= 0.6

        if sampled:
            confidence *= 0.95

        if child_table.name.lower() == parent_table.name.lower():
            # Self-references are real (manager_id) but rarer.
            confidence *= 0.90 if name_score >= 0.8 else 0.70

        confidence = round(min(0.98, confidence), 4)
        if confidence < self.settings.min_fk_confidence:
            return None
        return confidence

    def _keep_best(
        self,
        best: dict[tuple[str, str], Relationship],
        pair: tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float],
        child_sample: _ColumnSample,
        matched: int,
        total: int,
        parent_density: float | None,
        sampled: bool,
    ) -> None:
        """Score one measured candidate and keep it if it beats the incumbent."""
        child_table, child_col, parent_table, parent_col, name_score, _ = pair
        if total <= 0:
            return
        inclusion = matched / total
        confidence = self._score(pair, child_sample, inclusion, parent_density, sampled)
        if confidence is None:
            return
        uniqueness = parent_col.distinct_fraction or 1.0
        evidence_factor = evidence_factor_for_density(child_sample.values, parent_density)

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
                f"{matched}/{total} distinct child values "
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
            # On a tie (typically a 1:1 pair with identical value sets) the
            # evidence cannot orient the edge, so prefer the direction whose
            # parent table is named after the column: orders.customer_id ->
            # customers.customer_id, not the reverse.
            if incumbent is None or (
                rel.confidence, owns_column(rel.parent_table, rel.parent_column)
            ) > (
                incumbent.confidence,
                owns_column(incumbent.parent_table, incumbent.parent_column),
            ):
                by_pair[pair] = rel
        return sorted(by_pair.values(), key=lambda r: (-r.confidence, r.key))

    def _parent_candidates(
        self, tables: Sequence[TableProfile]
    ) -> list[tuple[TableProfile, ColumnProfile]]:
        """Columns that could sit on the *referenced* side of a foreign key.

        A parent column must be effectively unique: either declared unique / a
        single-column primary key, or measured to have one distinct value per
        non-null row. On tables profiled from a sample the measurement covers
        the sample only; that is still accepted, because otherwise no large
        table without declared keys could ever be referenced.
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
                    col.distinct_count > 0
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

    def _sample_cap(self, table: TableProfile) -> int:
        """Distinct-value sample size for a column of ``table``.

        Grows with the table -- a fixed number of values is a vanishing
        fraction of a large table -- between the configured floor and ceiling.
        """
        s = self.settings
        scaled = int(table.row_count * s.distinct_sample_fraction)
        return max(s.distinct_sample_limit, min(s.distinct_sample_max, scaled))

    def _sample_parent(self, table: TableProfile, col: ColumnProfile) -> None:
        """Hold a parent column's values in memory only when they all fit.

        A partial parent sample is useless for containment -- two independent
        slices of the same key column barely overlap -- so a parent that does
        not fit is marked non-exhaustive and checked in the database instead.
        """
        cap = self.settings.distinct_sample_max
        if col.distinct_is_exact and col.distinct_count > cap:
            # Still take an ordinary sample: the column may be a child too.
            cap = self._sample_cap(table)
        self._sample_column(table, col, cap)

    def _parent_density(self, col: ColumnProfile, sample: _ColumnSample) -> float | None:
        """Integer density of a parent column (see :func:`integer_density`).

        Taken from the values when all are held; otherwise estimated from the
        profiled distinct count and min/max, since an arbitrary slice of a
        dense key column is not itself dense.
        """
        if sample.exhaustive:
            return integer_density(sample.values)
        try:
            low, high = int(str(col.min_value)), int(str(col.max_value))
        except (TypeError, ValueError):
            return None
        span = high - low + 1
        if span <= 0 or col.distinct_count <= 0:
            return None
        return min(1.0, col.distinct_count / span)

    def _db_inclusion(
        self,
        pair: tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float],
        cap: int,
    ) -> tuple[int, int] | None:
        """Containment of a child sample in the *entire* parent column.

        Returns ``(sampled distinct child values, how many exist in the
        parent)``, or ``None`` if the query failed or timed out.
        """
        child_table, child_col, parent_table, parent_col, _, _ = pair
        dialect = self.db.dialect

        def qualified(table: TableProfile) -> str:
            name = quote_identifier(table.name, dialect)
            return f"{quote_identifier(table.schema, dialect)}.{name}" if table.schema else name

        ccol = quote_identifier(child_col.name, dialect)
        pcol = quote_identifier(parent_col.name, dialect)
        value, parent_value = "s.v", pcol
        if type_family(child_col.data_type) != type_family(parent_col.data_type):
            value, parent_value = "CAST(s.v AS TEXT)", f"CAST({pcol} AS TEXT)"

        sql = (
            f"WITH s AS (SELECT DISTINCT {ccol} AS v FROM {qualified(child_table)} "
            f"WHERE {ccol} IS NOT NULL LIMIT {cap}) "
            f"SELECT (SELECT COUNT(*) FROM s), "
            f"(SELECT COUNT(*) FROM s WHERE {value} IN "
            f"(SELECT {parent_value} FROM {qualified(parent_table)} WHERE {pcol} IS NOT NULL))"
        )
        result = self.db.execute(sql, row_limit=1)
        if not result.ok or not result.rows:
            log.debug(
                "In-database inclusion check failed for %s -> %s: %s",
                child_col.qualified_name, parent_col.qualified_name, result.error,
            )
            return None
        total, matched = result.rows[0]
        return int(total or 0), int(matched or 0)

    def _sample_column(self, table: TableProfile, col: ColumnProfile, cap: int) -> None:
        """Fetch up to ``cap`` distinct values for one column."""
        if col.qualified_name in self._samples:
            return

        dialect = self.db.dialect
        qtable = quote_identifier(table.name, dialect)
        if table.schema:
            qtable = f"{quote_identifier(table.schema, dialect)}.{qtable}"
        qcol = quote_identifier(col.name, dialect)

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
