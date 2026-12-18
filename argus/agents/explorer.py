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
from ..values import (
    is_canonical,
    normalize_value,
    sql_noncanonical,
    sql_normalize,
    sql_sample_key,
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


@dataclass
class _ColumnSample:
    """Distinct values sampled from one column, plus whether that was complete.

    ``size`` counts the raw distinct values fetched (before normalisation
    merges any), and ``canonical`` records that every one of them already
    was its own normalised form (see :func:`~argus.values.is_canonical`).
    """

    values: frozenset[str]
    exhaustive: bool
    size: int = 0
    canonical: bool = False
    # A partial sample drawn in the fixed hash order: a uniform pseudo-random
    # subset of the column's values (see Explorer._implausible).
    random: bool = False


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
    child_values: frozenset[str],
    parent_density: float | None,
    settings: ExplorationSettings | None = None,
) -> float:
    """:func:`inclusion_evidence_factor` given an already-known parent density,
    for parents too large to hold in memory.

    The density breakpoints and factors come from ``settings`` (defaults:
    0.85 -> 0.5, 0.5 -> 0.75).
    """
    if parent_density is None:
        return 1.0  # non-integer domains do not overlap by accident
    if integer_density(child_values) is None:
        return 1.0
    dense_density, dense_factor = 0.85, 0.5
    semidense_density, semidense_factor = 0.5, 0.75
    if settings is not None:
        dense_density, dense_factor = settings.dense_density, settings.dense_factor
        semidense_density = settings.semidense_density
        semidense_factor = settings.semidense_factor
    if parent_density >= dense_density:
        return dense_factor
    if parent_density >= semidense_density:
        return semidense_factor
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


def partition_names(database: Database, schema: str | None) -> set[str]:
    """Lower-case names of PostgreSQL partitions in ``schema``.

    A partition holds a slice of its partitioned parent's rows. Listing it
    as a table of its own would duplicate the parent -- every key of one
    "included" in the other -- and hand the LLM a dozen copies of one table,
    so exploration and drift detection both leave partitions out; queries
    reach their rows through the parent.
    """
    if not database.dialect.startswith("postgres") or not schema:
        return set()
    result = database.execute(
        "SELECT c.relname FROM pg_catalog.pg_class AS c "
        "JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace "
        "WHERE c.relispartition AND n.nspname = :schema",
        params={"schema": schema},
    )
    if not result.ok:
        log.warning("Could not list partitions: %s", result.error)
        return set()
    return {str(row[0]).lower() for row in result.rows}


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
        self._tables_by_name: dict[str, TableProfile] = {}
        self._canonical_parents: dict[str, bool] = {}

    # ----------------------------------------------------------------- public

    def explore(self, progress: ProgressFn | None = None) -> SchemaSnapshot:
        """Run the full three-phase exploration."""
        started = time.monotonic()
        self._samples.clear()
        self._canonical_parents.clear()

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
        self._canonical_parents.clear()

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
            views = set(inspector.get_view_names(schema=schema))
        except Exception:  # some dialects/permissions do not expose views
            views = set()
        names += sorted(views - set(names))
        partitions = partition_names(self.db, schema)

        tables: list[TableProfile] = []
        for name in names:
            if name.startswith("sqlite_") or name.lower() in partitions:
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
                is_view=name in views,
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
                wants_extrema = self._wants_extrema(col)
                selects.append(f"COUNT({qcol})")
                selects.append(f"COUNT(DISTINCT {qcol})")
                if wants_extrema:
                    selects.append(f"MIN({qcol})")
                    selects.append(f"MAX({qcol})")
                layout.append((col, wants_extrema))

            sql = f"SELECT {', '.join(selects)} FROM {source}"
            result = self.db.execute(sql, row_limit=1, deterministic=True)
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

    def _wants_extrema(self, col: ColumnProfile) -> bool:
        """Whether MIN/MAX can be taken over ``col``.

        PostgreSQL defines no ordering aggregates for uuid, boolean, json,
        tsvector, geometric, and similar types. One such column in a batched
        profiling query used to fail the whole batch, dropping every column
        of the table to slow per-column profiling without min/max. Extrema
        are only used for integer density and display, so they are taken
        where every dialect supports them: numbers, dates and times, and
        character text. SQLite orders any value, including untyped columns.
        """
        family = type_family(col.data_type)
        if family == "blob":
            return False
        if not self.db.dialect.startswith("postgres"):
            return True
        if family == "text":
            lowered = (col.data_type or "").lower()
            return not any(marker in lowered for marker in ("uuid", "enum", "[]"))
        return family in ("integer", "real", "date", "datetime", "time")

    def _profile_column_individually(
        self, col: ColumnProfile, source: str, rows: int, sampled: bool
    ) -> None:
        qcol = quote_identifier(col.name, self.db.dialect)
        result = self.db.execute(
            f"SELECT COUNT({qcol}), COUNT(DISTINCT {qcol}) FROM {source}",
            row_limit=1,
            deterministic=True,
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
        result = self.db.execute(
            f"SELECT {select} FROM {source} LIMIT {count}", row_limit=count, deterministic=True
        )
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
        Composite keys, when enabled, are searched after the single-column
        pass (see :meth:`_infer_composite`).
        """
        inferred = self._infer_single_column(tables, declared, report, focus)
        if self.settings.composite_fks:
            report("Searching for composite foreign keys", 0.96)
            known = {r.key.lower() for r in inferred} | {r.key.lower() for r in declared}
            for rel in self._infer_composite(tables, focus):
                if rel.key.lower() not in known:
                    known.add(rel.key.lower())
                    inferred.append(rel)
        for rel in inferred:
            self._annotate_join_hint(rel)
        return inferred

    _JOIN_HINT_SAMPLE = 500

    def _annotate_join_hint(self, rel: Relationship) -> None:
        """Record how to write the join when a plain ``=`` would miss matches.

        Inference compares normalised values (trimmed, case-folded), so it
        finds ``cities.country_code = 'ab1'`` -> ``countries.code = 'AB1'``.
        The SQL generator would write ``=`` and match nothing. Text keys are
        re-checked with the database's own ``=``; if they agree only after
        ``LOWER(TRIM(...))``, that is written into the relationship.
        """
        child = self._tables_by_name.get(rel.child_table.lower())
        parent = self._tables_by_name.get(rel.parent_table.lower())
        if child is None or parent is None:
            return
        ccol, pcol = child.column(rel.child_column), parent.column(rel.parent_column)
        if ccol is None or pcol is None:
            return
        if type_family(ccol.data_type) != "text" or type_family(pcol.data_type) != "text":
            return
        dialect = self.db.dialect
        c, p = quote_identifier(ccol.name, dialect), quote_identifier(pcol.name, dialect)
        parent_sql = self._qualified(parent)
        sql = (
            f"WITH s AS (SELECT DISTINCT {c} AS v FROM {self._qualified(child)} "
            f"WHERE {c} IS NOT NULL LIMIT {self._JOIN_HINT_SAMPLE}) "
            f"SELECT COUNT(*), "
            f"SUM(CASE WHEN v IN (SELECT {p} FROM {parent_sql}) THEN 1 ELSE 0 END), "
            f"SUM(CASE WHEN LOWER(TRIM(v)) IN (SELECT LOWER(TRIM({p})) FROM {parent_sql}) "
            f"THEN 1 ELSE 0 END) FROM s"
        )
        result = self.db.execute(sql, row_limit=1)
        if not result.ok or not result.rows:
            return
        total, exact, folded = (int(v or 0) for v in result.rows[0])
        bar = self.settings.min_inclusion
        if total and exact / total < bar <= folded / total:
            rel.join_hint = (
                f"values match only ignoring letter case and spaces; join with "
                f"LOWER(TRIM({rel.child_table}.{ccol.name})) = "
                f"LOWER(TRIM({rel.parent_table}.{pcol.name}))"
            )

    def _infer_single_column(
        self,
        tables: Sequence[TableProfile],
        declared: Sequence[Relationship],
        report: ProgressFn,
        focus: set[str] | None = None,
    ) -> list[Relationship]:
        """The single-column inclusion-dependency search."""
        already = {(r.child_table.lower(), r.child_column.lower()) for r in declared}
        self._tables_by_name = {t.name.lower(): t for t in tables}

        self._exact_parent_stats(tables)
        parents = self._parent_candidates(tables)
        if not parents:
            return []

        # Build the candidate pair list before touching the database, so we
        # only sample columns that actually take part in a candidate.
        pairs: list[tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float]] = []
        for child_table in tables:
            if child_table.is_view:
                continue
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
        screened = 0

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
                if self._implausible(child_sample, pair[3]):
                    screened += 1
                    continue
                counts = self._db_inclusion(
                    pair, self._sample_cap(child_table), child_sample
                )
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

        log.info(
            "Relationship inference ran %d in-database inclusion check(s); "
            "%d candidate(s) were screened out by the parent sample",
            db_checks, screened,
        )
        return self._drop_weaker_directions(best.values())

    # ------------------------------------------------------ composite keys

    _MAX_COMPOSITE_WIDTH = 4

    def _infer_composite(
        self, tables: Sequence[TableProfile], focus: set[str] | None
    ) -> list[Relationship]:
        """Foreign keys that reference a multi-column key as a unit.

        Single-column search cannot see these: no one column of
        ``section(course_id, sec_id, semester, year)`` is unique, so none
        is a parent candidate. Here the parent is a declared multi-column
        primary key or unique constraint (2-4 columns, none of them unique on
        its own -- otherwise the key is not minimal and single-column search
        already covers it). Candidate generation is kept tight for
        precision: the child table must have a column of *exactly the same
        name* for every key column, with compatible types. The child's
        distinct tuples are then tested for inclusion in the parent's, and a
        pass is reported the way the benchmarks score it: one edge per
        column pair.

        Two guards keep precision up:

        * **Peers.** When the child's matching columns are also a key of the
          child, and the parent's tuples are just as included in the child,
          the two tables are peers keyed the same way (enrollments and
          degrees, both by (campus, year)) -- values cannot say either one
          references the other, so neither edge is reported.
        * **Transitive matches.** A child that matches several composite
          keys reports only the widest: circulation_history(document_id,
          draft_number, copy_number) references draft_copies, not also
          document_drafts(document_id, draft_number), which draft_copies
          itself references.
        """
        matches: dict[str, list[tuple[set[str], list[Relationship]]]] = {}
        for parent in tables:
            if parent.is_view:
                continue
            for key in self._composite_keys(parent):
                pcols = [parent.column(name) for name in key]
                if any(c is None for c in pcols):
                    continue
                for child in tables:
                    if (
                        child.is_view
                        or child.name.lower() == parent.name.lower()
                        or child.row_count == 0
                    ):
                        continue
                    if (
                        focus is not None
                        and child.name.lower() not in focus
                        and parent.name.lower() not in focus
                    ):
                        continue
                    ccols = [child.column(c.name) for c in pcols]
                    if any(c is None for c in ccols):
                        continue
                    if not all(
                        types_compatible(type_family(c.data_type), type_family(p.data_type))
                        for c, p in zip(ccols, pcols)
                    ):
                        continue
                    rels = self._measure_composite(child, ccols, parent, pcols)
                    if not rels:
                        continue
                    mapped = {c.name.lower() for c in ccols}
                    child_key = mapped in [
                        {n.lower() for n in k} for k in self._composite_keys(child)
                    ]
                    if child_key:
                        reverse = self._tuple_inclusion(parent, pcols, child, ccols)
                        if reverse is None:
                            continue
                        total, matched, _ = reverse
                        if total and matched / total >= self.settings.min_inclusion:
                            continue  # peers: no orientation, no edge
                    matches.setdefault(child.name.lower(), []).append((mapped, rels))

        found: list[Relationship] = []
        for candidates in matches.values():
            for mapped, rels in candidates:
                if any(mapped < other for other, _ in candidates):
                    continue  # a wider key of the same child explains it
                found.extend(rels)
        return found

    def _composite_keys(self, table: TableProfile) -> list[list[str]]:
        keys: list[list[str]] = []
        seen: set[tuple[str, ...]] = set()
        candidates = [table.primary_key] + list(table.unique_constraints)
        for key in candidates:
            if not 2 <= len(key) <= self._MAX_COMPOSITE_WIDTH:
                continue
            marker = tuple(sorted(c.lower() for c in key))
            if marker in seen:
                continue
            cols = [table.column(name) for name in key]
            if any(c is None or type_family(c.data_type) == "blob" for c in cols):
                continue
            if any(self._parent_eligible(table, c) for c in cols):  # type: ignore[arg-type]
                continue  # not minimal: one column is unique by itself
            seen.add(marker)
            keys.append(list(key))
        return keys

    def _tuple_inclusion(
        self,
        child: TableProfile,
        ccols: list[ColumnProfile],
        parent: TableProfile,
        pcols: list[ColumnProfile],
    ) -> tuple[int, int, bool] | None:
        """``(sampled distinct child tuples, how many exist in the parent,
        whether the sample was partial)``, or ``None`` if the query failed.

        Tuples are sampled in a fixed hash order, like single columns, and
        compared raw (as text across type families).
        """
        dialect = self.db.dialect
        cap = self._sample_cap(child)
        names = [f"v{i}" for i in range(len(ccols))]
        qc = [quote_identifier(c.name, dialect) for c in ccols]
        qp = [quote_identifier(p.name, dialect) for p in pcols]

        distinct = (
            "SELECT DISTINCT "
            + ", ".join(f"{q} AS {n}" for q, n in zip(qc, names))
            + f" FROM {self._qualified(child)} WHERE "
            + " AND ".join(f"{q} IS NOT NULL" for q in qc)
        )
        joined = " || '|' || ".join(f"CAST(d.{n} AS TEXT)" for n in names)
        key = sql_sample_key(f"({joined})", dialect)
        order = f" ORDER BY {key}, " + ", ".join(f"d.{n}" for n in names) if key else ""
        sample = (
            "SELECT " + ", ".join(f"d.{n} AS {n}" for n in names)
            + f" FROM ({distinct}) AS d{order} LIMIT {cap}"
        )

        child_side, parent_side = [], []
        for n, c, p, q in zip(names, ccols, pcols, qp):
            if type_family(c.data_type) != type_family(p.data_type):
                child_side.append(f"CAST(s.{n} AS TEXT)")
                parent_side.append(f"CAST({q} AS TEXT)")
            else:
                child_side.append(f"s.{n}")
                parent_side.append(q)
        sql = (
            f"WITH s AS ({sample}) "
            f"SELECT (SELECT COUNT(*) FROM s), "
            f"(SELECT COUNT(*) FROM s WHERE ({', '.join(child_side)}) IN "
            f"(SELECT {', '.join(parent_side)} FROM {self._qualified(parent)} WHERE "
            + " AND ".join(f"{q} IS NOT NULL" for q in qp)
            + ")), "
            f"(SELECT COUNT(*) FROM (SELECT 1 AS one FROM ({distinct}) AS e "
            f"LIMIT {cap + 1}) AS f)"
        )
        result = self.db.execute(sql, row_limit=1)
        if not result.ok or not result.rows:
            log.debug(
                "Composite inclusion check failed for %s -> %s: %s",
                child.name, parent.name, result.error,
            )
            return None
        total, matched, available = (int(v or 0) for v in result.rows[0])
        return total, matched, available > cap

    def _measure_composite(
        self,
        child: TableProfile,
        ccols: list[ColumnProfile],
        parent: TableProfile,
        pcols: list[ColumnProfile],
    ) -> list[Relationship]:
        """Tuple inclusion of ``child(ccols)`` in ``parent(pcols)``, scored."""
        measured = self._tuple_inclusion(child, ccols, parent, pcols)
        if measured is None:
            return []
        total, matched, sampled = measured
        if total < max(3, self.settings.min_child_distinct):
            return []
        inclusion = matched / total
        if inclusion < self.settings.min_inclusion:
            return []

        s = self.settings
        type_score = sum(
            type_compatibility_score(type_family(c.data_type), type_family(p.data_type))
            for c, p in zip(ccols, pcols)
        ) / len(ccols)
        confidence = (
            s.weight_inclusion * inclusion
            + s.weight_name * 1.0  # every column name matches exactly
            + s.weight_uniqueness * 1.0  # the key is declared unique as a unit
            + s.weight_type * type_score
        )
        if sampled:
            confidence *= s.penalty_sampled
        confidence = round(min(0.98, confidence), 4)
        if confidence < s.min_fk_confidence:
            return []

        child_key = ", ".join(c.name for c in ccols)
        parent_key = f"{parent.name}({', '.join(p.name for p in pcols)})"
        notes = (
            f"{matched}/{total} distinct ({child_key}) tuples ({inclusion:.0%}) appear in "
            f"the composite key {parent_key}; every key column is matched by name."
        )
        return [
            Relationship(
                child_table=child.name,
                child_column=c.name,
                parent_table=parent.name,
                parent_column=p.name,
                confidence=confidence,
                sources=[
                    EvidenceSource.VALUE_OVERLAP,
                    EvidenceSource.NAME_MATCH,
                    EvidenceSource.UNIQUENESS,
                ],
                inclusion=inclusion,
                parent_uniqueness=1.0,
                name_similarity=1.0,
                sampled=sampled,
                notes=notes,
            )
            for c, p in zip(ccols, pcols)
        ]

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
        s = self.settings
        evidence_factor = evidence_factor_for_density(child_sample.values, parent_density, s)
        confidence = (
            s.weight_inclusion * (inclusion * evidence_factor)
            + s.weight_name * name_score
            + s.weight_uniqueness * min(1.0, uniqueness)
            + s.weight_type * type_score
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
            confidence *= s.penalty_surrogate_pk

        # A two-value child column is contained in almost any domain.
        if len(child_sample.values) < 3 and parent_col.distinct_count > 20:
            confidence *= s.penalty_tiny_domain

        if sampled:
            confidence *= s.penalty_sampled

        if child_table.name.lower() == parent_table.name.lower():
            # Self-references are real (manager_id) but rarer.
            confidence *= (
                s.penalty_self_reference_named if name_score >= 0.8 else s.penalty_self_reference
            )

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
        evidence_factor = evidence_factor_for_density(
            child_sample.values, parent_density, self.settings
        )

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
        non-null row. On tables profiled from a sample, the sampled
        measurement only nominates a column: :meth:`_exact_parent_stats`
        re-measures it over the whole table first, so a column that is
        unique in the sample but repeats later is not accepted.
        """
        candidates: list[tuple[TableProfile, ColumnProfile]] = []
        for table in tables:
            if table.is_view:
                continue
            for col in table.columns:
                if self._parent_eligible(table, col):
                    candidates.append((table, col))
        return candidates

    @staticmethod
    def _declared_unique(table: TableProfile, col: ColumnProfile) -> bool:
        """Unique by declaration: a unique constraint or a single-column primary key."""
        return col.is_unique or (len(table.primary_key) == 1 and col.is_primary_key)

    def _parent_eligible(self, table: TableProfile, col: ColumnProfile) -> bool:
        """Whether ``col`` may sit on the referenced side, on its current statistics."""
        if type_family(col.data_type) == "blob":
            return False
        if col.distinct_count <= 1:
            return False
        measured_unique = col.distinct_count > 0 and col.distinct_count == (
            col.row_count - col.null_count
        )
        return self._declared_unique(table, col) or measured_unique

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

    # The screen below rejects a candidate only when at least this many
    # child values were expected in the parent's sample...
    _SCREEN_MIN_EXPECTED = 50.0
    # ...and fewer than this fraction of them were seen.
    _SCREEN_MAX_RATIO = 0.25

    def _implausible(self, child_sample: _ColumnSample, parent_col: ColumnProfile) -> bool:
        """Whether a parent's own sample already rules out the inclusion.

        A parent too large to hold in memory still has a partial sample,
        drawn in a fixed hash order -- in effect a uniform random subset of
        its distinct values. If at least ``min_inclusion`` of the child's
        values were in the parent, about ``n * min_inclusion * T / N`` of them
        (``n`` sampled of ``N`` parent values, ``T`` child values) would turn
        up in that subset. When that expectation is at least 50 and fewer
        than a quarter of it are seen, the candidate is rejected without
        scanning the parent in the database. By a Chernoff bound the chance
        of rejecting a true inclusion this way is below 1e-6.

        Only exact parent counts are used; otherwise nothing is screened.
        """
        parent_sample = self._samples.get(parent_col.qualified_name)
        if (
            parent_sample is None
            or parent_sample.exhaustive
            or not parent_sample.random
            or not parent_sample.values
        ):
            return False
        if not parent_col.distinct_is_exact or parent_col.distinct_count <= 0:
            return False
        sampled = len(parent_sample.values)
        total = parent_col.distinct_count
        if sampled >= total:
            return False
        child = len(child_sample.values)
        expected = sampled * self.settings.min_inclusion * min(child, total) / total
        if expected < self._SCREEN_MIN_EXPECTED:
            return False
        observed = len(child_sample.values & parent_sample.values)
        return observed < self._SCREEN_MAX_RATIO * expected

    def _parent_density(self, col: ColumnProfile, sample: _ColumnSample) -> float | None:
        """Integer density of a parent column (see :func:`integer_density`).

        Taken from the values when all are held. Otherwise it comes from the
        column's distinct count and min/max, which for every parent candidate
        of a sampled table are exact whole-table figures (see
        :meth:`_exact_parent_stats`). An estimate from a sample would be
        badly wrong: 200k sampled values of a 10M-span dense key would read
        as density 0.02 instead of ~1.0, and the coincidence discount would
        never apply.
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
        distinct = col.distinct_count
        if not col.distinct_is_exact and col.is_unique:
            # The exact statistics query failed. A declared-unique column has
            # one distinct value per non-null row, so scale the sampled
            # non-null fraction up to the whole table instead.
            distinct = max(distinct, round(self._table_rows(col) * (1.0 - col.null_fraction)))
        return min(1.0, distinct / span)

    def _table_rows(self, col: ColumnProfile) -> int:
        table = self._tables_by_name.get(col.table.lower())
        return table.row_count if table is not None else col.row_count

    def _exact_parent_stats(self, tables: Sequence[TableProfile]) -> None:
        """Replace sampled statistics with exact ones for potential parents.

        On a table profiled from a sample, a column that is unique *within
        the sample* may still repeat further on, and accepting it as a parent
        is a false-positive source. Its min/max and distinct count are also
        the sample's, which corrupts the density estimate behind the
        coincidence discount. So every column of a sampled table that would
        qualify as a parent is measured over the whole table -- one query
        per table, falling back to one per column -- and its profile updated
        with the exact figures. A column that turns out not to be unique is
        then rejected by :meth:`_parent_candidates` like any other.

        Declared-unique columns skip ``COUNT(DISTINCT)``: the constraint
        already guarantees one distinct value per non-null row. If even the
        per-column query fails (a timeout on a huge table), the sampled
        figures are kept, which is the previous behaviour.
        """
        dialect = self.db.dialect
        for table in tables:
            if table.row_count <= 0:
                continue
            wanted = [
                col
                for col in table.columns
                if not col.distinct_is_exact and self._parent_eligible(table, col)
            ]
            if not wanted:
                continue
            qtable = self._qualified(table)

            def exprs(col: ColumnProfile, table: TableProfile = table) -> list[str]:
                qcol = quote_identifier(col.name, dialect)
                parts = [f"COUNT({qcol})"]
                if not self._declared_unique(table, col):
                    parts.append(f"COUNT(DISTINCT {qcol})")
                if self._wants_extrema(col):
                    parts += [f"MIN({qcol})", f"MAX({qcol})"]
                return parts

            def apply(
                col: ColumnProfile, row: Sequence[Any], table: TableProfile = table
            ) -> None:
                values = list(row)
                non_null = int(values.pop(0) or 0)
                distinct = (
                    non_null if self._declared_unique(table, col) else int(values.pop(0) or 0)
                )
                col.row_count = table.row_count
                col.null_count = max(0, table.row_count - non_null)
                col.distinct_count = distinct
                col.distinct_is_exact = True
                if self._wants_extrema(col):
                    low, high = values
                    col.min_value = None if low is None else str(low)[:120]
                    col.max_value = None if high is None else str(high)[:120]

            select = ", ".join(e for col in wanted for e in exprs(col))
            result = self.db.execute(f"SELECT {select} FROM {qtable}", row_limit=1)
            if result.ok and result.rows:
                row = result.rows[0]
                cursor = 0
                for col in wanted:
                    width = len(exprs(col))
                    apply(col, row[cursor : cursor + width])
                    cursor += width
                continue

            for col in wanted:
                single = self.db.execute(
                    f"SELECT {', '.join(exprs(col))} FROM {qtable}", row_limit=1
                )
                if single.ok and single.rows:
                    apply(col, single.rows[0])
                else:
                    log.warning(
                        "Could not verify uniqueness of %s over the whole table (%s); "
                        "keeping its sampled statistics",
                        col.qualified_name, single.error,
                    )

    def _db_inclusion(
        self,
        pair: tuple[TableProfile, ColumnProfile, TableProfile, ColumnProfile, float, float],
        cap: int,
        child_sample: _ColumnSample,
    ) -> tuple[int, int] | None:
        """Containment of a child sample in the *entire* parent column.

        Returns ``(sampled distinct child values, how many exist in the
        parent)``, or ``None`` if the query failed or timed out.

        Values must compare exactly as they do in memory, through
        :func:`~argus.values.normalize_value` -- otherwise "007" against 7,
        or "ABC" against "abc", would match when the parent fits in memory
        and fail when it does not. Raw values are compared first, since that
        can use an index; when every child value matches raw, it matches
        normalised too. An incomplete raw match is re-measured on normalised
        values -- unless the child sample and the whole parent column hold
        only canonical values, for which raw and normalised comparison
        agree, so the re-measurement could not change the answer.
        """
        child_table, child_col, parent_table, parent_col, _, _ = pair
        dialect = self.db.dialect
        child_family = type_family(child_col.data_type)
        parent_family = type_family(parent_col.data_type)

        pcol = quote_identifier(parent_col.name, dialect)
        # A sample the unordered query already fetched in full is the same
        # set in any order; only a partial one needs the fixed hash order --
        # and only if the in-memory sample could be drawn that way too (on a
        # huge column the hash-ordered sample can time out, in which case
        # the scan-order sample it fell back to is matched here).
        complete = child_sample.exhaustive and child_sample.size <= cap
        fell_back = not child_sample.exhaustive and not child_sample.random
        ordered = not complete and not fell_back
        parent_source = f"{self._qualified(parent_table)} WHERE {pcol} IS NOT NULL"

        value, parent_value = "s.v", pcol
        if child_family != parent_family:
            value, parent_value = "CAST(s.v AS TEXT)", f"CAST({pcol} AS TEXT)"

        def raw_check(child_values: str) -> tuple[int, int] | None:
            return self._count_inclusion(
                f"WITH s AS ({child_values}) "
                f"SELECT (SELECT COUNT(*) FROM s), "
                f"(SELECT COUNT(*) FROM s WHERE {value} IN "
                f"(SELECT {parent_value} FROM {parent_source}))",
                pair,
            )

        child_values = self._distinct_sql(child_table, child_col, cap, ordered=ordered)
        raw = raw_check(child_values)
        if raw is None and ordered:
            # Sorting the child's values on top of the containment check can
            # exceed the time budget; a scan-order sample beats no answer.
            log.warning(
                "Hash-ordered inclusion check %s -> %s failed; retrying in scan order",
                child_col.qualified_name, parent_col.qualified_name,
            )
            child_values = self._distinct_sql(child_table, child_col, cap, ordered=False)
            raw = raw_check(child_values)
        if raw is None or raw[1] >= raw[0]:
            return raw
        if child_sample.canonical and self._parent_canonical(parent_table, parent_col):
            return raw

        child_norm = sql_normalize("u.v", child_family, dialect)
        parent_norm = sql_normalize(pcol, parent_family, dialect)
        if child_norm is None or parent_norm is None:
            return raw
        normalised = self._count_inclusion(
            f"WITH s AS (SELECT DISTINCT {child_norm} AS v FROM ({child_values}) AS u "
            f"WHERE {child_norm} IS NOT NULL) "
            f"SELECT (SELECT COUNT(*) FROM s), "
            f"(SELECT COUNT(*) FROM s WHERE s.v IN "
            f"(SELECT {parent_norm} FROM {parent_source}))",
            pair,
        )
        # A failed normalised check (a timeout, say) keeps the raw verdict.
        return normalised if normalised is not None else raw

    def _parent_canonical(self, table: TableProfile, col: ColumnProfile) -> bool:
        """Whether every value of a parent column is provably canonical (cached)."""
        key = col.qualified_name
        if key not in self._canonical_parents:
            count_sql = sql_noncanonical(
                quote_identifier(col.name, self.db.dialect),
                type_family(col.data_type),
                self.db.dialect,
            )
            canonical = False
            if count_sql == "0":
                canonical = True
            elif count_sql is not None:
                result = self.db.execute(
                    f"SELECT {count_sql} FROM {self._qualified(table)}", row_limit=1
                )
                canonical = bool(
                    result.ok and result.rows and int(result.rows[0][0] or 0) == 0
                )
            self._canonical_parents[key] = canonical
        return self._canonical_parents[key]

    def _count_inclusion(self, sql: str, pair: tuple) -> tuple[int, int] | None:
        result = self.db.execute(sql, row_limit=1)
        if not result.ok or not result.rows:
            log.debug(
                "In-database inclusion check failed for %s -> %s: %s",
                pair[1].qualified_name, pair[3].qualified_name, result.error,
            )
            return None
        total, matched = result.rows[0]
        return int(total or 0), int(matched or 0)

    def _qualified(self, table: TableProfile) -> str:
        dialect = self.db.dialect
        name = quote_identifier(table.name, dialect)
        return f"{quote_identifier(table.schema, dialect)}.{name}" if table.schema else name

    def _distinct_sql(
        self, table: TableProfile, col: ColumnProfile, limit: int, *, ordered: bool = True
    ) -> str:
        """Up to ``limit`` distinct non-null values of one column.

        ``ordered`` draws them in a fixed pseudo-random order (a hash of each
        value, see :func:`~argus.values.sample_key`), so a partial sample is
        the same on every run regardless of physical layout, vacuuming, or
        parallel scans, without the bias of taking the lowest values. The
        in-memory and in-database paths share this query, so they sample the
        same values. Where the dialect has no hash, the order is the scan's.
        """
        dialect = self.db.dialect
        qcol = quote_identifier(col.name, dialect)
        distinct = (
            f"SELECT DISTINCT {qcol} AS v FROM {self._qualified(table)} "
            f"WHERE {qcol} IS NOT NULL"
        )
        key = sql_sample_key("d.v", dialect) if ordered else None
        if key is None:
            return f"{distinct} LIMIT {limit}"
        return f"SELECT d.v AS v FROM ({distinct}) AS d ORDER BY {key}, d.v LIMIT {limit}"

    def _sample_column(self, table: TableProfile, col: ColumnProfile, cap: int) -> None:
        """Fetch up to ``cap`` distinct values for one column.

        The unordered query comes first: it stops after ``cap + 1`` distinct
        values, and when the column has no more than ``cap`` of them it
        returns all of them, in whatever order -- complete, so deterministic.
        Only a column with more distinct values than that is re-sampled in
        the fixed hash order, which has to read and sort all of them.
        """
        if col.qualified_name in self._samples:
            return

        result = self.db.execute(
            self._distinct_sql(table, col, cap + 1, ordered=False),
            row_limit=cap + 1,
            deterministic=True,
        )
        hash_ordered = False
        if result.ok and len(result.rows) > cap:
            ordered = self.db.execute(
                self._distinct_sql(table, col, cap + 1), row_limit=cap + 1
            )
            if ordered.ok:
                result = ordered
                hash_ordered = sql_sample_key("v", self.db.dialect) is not None
            else:
                # Sorting a huge column can exceed the time budget where
                # stopping at the first cap+1 values did not. A scan-order
                # sample is better than none.
                log.warning(
                    "Hash-ordered sample of %s failed (%s); keeping the scan-order one",
                    col.qualified_name, ordered.error,
                )
        if not result.ok:
            log.debug("Could not sample %s: %s", col.qualified_name, result.error)
            self._samples[col.qualified_name] = _ColumnSample(frozenset(), True)
            return

        exhaustive = len(result.rows) <= cap
        raw = [row[0] for row in result.rows[:cap]]
        values = {normalize_value(value) for value in raw}
        values.discard(None)
        self._samples[col.qualified_name] = _ColumnSample(
            frozenset(values),  # type: ignore[arg-type]
            exhaustive,
            size=len(raw),
            # One Python type only: 7 and "7" are both canonical, yet are two
            # raw values that normalise to one.
            canonical=len({type(value) for value in raw}) <= 1
            and all(is_canonical(value) for value in raw),
            random=hash_ordered and not exhaustive,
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
