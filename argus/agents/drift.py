"""Schema drift detection.

Persistent memory is only safe if ARGUS can tell when the database has moved
underneath it. Drift detection is deliberately cheap: it reads the catalog
(never the data), hashes the structure of each table, and compares those
hashes against the ones recorded at the last exploration.

How often it runs depends on the database. On PostgreSQL with the ARGUS
event triggers installed, :mod:`argus.agents.drift_listener` is told which
tables a DDL command touched, and :func:`apply_schema_changes` diffs and
re-explores just those. Everywhere else (SQLite, or PostgreSQL without the
triggers) the check runs before every question. Reading the catalog for a few
dozen tables costs milliseconds; a full re-exploration with value sampling
costs seconds to minutes.

When drift is found, only the affected hypotheses are marked stale. Knowledge
about untouched tables survives.
"""

from __future__ import annotations

import logging
from typing import Any, Iterable

from sqlalchemy import inspect

from ..config import ExplorationSettings
from ..db import Database
from ..models import ColumnProfile, DriftReport, SchemaSnapshot, TableProfile
from .explorer import Explorer, catalog_schema, fingerprint_table, partition_names
from .memory import Memory

log = logging.getLogger("argus.drift")

#: What a caller needs to diff against a previous observation of its own:
#: the combined fingerprint, the per-table fingerprints, and the table
#: profiles those fingerprints were taken from.
Baseline = tuple[str, dict[str, str], dict[str, TableProfile]]


def baseline_from(tables: dict[str, TableProfile]) -> Baseline:
    """Package a structural snapshot as a baseline for the next check."""
    prints = {name: t.fingerprint for name, t in tables.items()}
    return _combine(prints), prints, dict(tables)


def structural_snapshot(
    database: Database, only: Iterable[str] | None = None
) -> dict[str, TableProfile]:
    """Read table structure from the catalog, without touching any rows.

    Row counts and column statistics are deliberately left at zero: the
    fingerprint covers structure only, so inserts and updates never register
    as drift. ``only`` restricts the read to those (unqualified) table names;
    a name that no longer exists is simply absent from the result.
    """
    inspector = inspect(database.engine)
    schema = catalog_schema(database, inspector)
    wanted = None if only is None else {n.lower() for n in only}

    out: dict[str, TableProfile] = {}
    try:
        names = list(inspector.get_table_names(schema=schema))
    except Exception as err:  # pragma: no cover - connection failures
        log.warning("Could not list tables: %s", err)
        return out

    try:
        names += list(inspector.get_view_names(schema=schema))
    except Exception:
        pass

    partitions = partition_names(database, schema)
    for name in sorted(set(names)):
        if name.startswith("sqlite_") or name.lower() in partitions:
            continue
        if wanted is not None and name.lower() not in wanted:
            continue
        try:
            columns = inspector.get_columns(name, schema=schema)
        except Exception as err:
            log.debug("Could not read columns for %s: %s", name, err)
            continue

        try:
            pk = inspector.get_pk_constraint(name, schema=schema) or {}
            pk_columns = list(pk.get("constrained_columns") or [])
        except Exception:
            pk_columns = []

        unique_sets: list[list[str]] = []
        try:
            for uc in inspector.get_unique_constraints(name, schema=schema) or []:
                cols = list(uc.get("column_names") or [])
                if cols:
                    unique_sets.append(cols)
        except Exception:
            pass
        try:
            for idx in inspector.get_indexes(name, schema=schema) or []:
                if idx.get("unique"):
                    cols = [c for c in (idx.get("column_names") or []) if c]
                    if cols:
                        unique_sets.append(cols)
        except Exception:
            pass

        single_unique = {u[0].lower() for u in unique_sets if len(u) == 1}
        if len(pk_columns) == 1:
            single_unique.add(pk_columns[0].lower())
        pk_lower = {c.lower() for c in pk_columns}

        table = TableProfile(
            name=name,
            schema=schema,
            primary_key=pk_columns,
            unique_constraints=unique_sets,
        )
        for col in columns:
            table.columns.append(
                ColumnProfile(
                    table=name,
                    name=col["name"],
                    data_type=str(col.get("type", "")),
                    nullable=bool(col.get("nullable", True)),
                    is_primary_key=col["name"].lower() in pk_lower,
                    is_unique=col["name"].lower() in single_unique,
                )
            )
        table.fingerprint = fingerprint_table(table)
        out[table.qualified_name] = table

    return out


class DriftDetector:
    """Compares live schema structure against what memory last recorded."""

    def __init__(self, database: Database, memory: Memory) -> None:
        self.db = database
        self.memory = memory

    def check(
        self,
        *,
        invalidate: bool = True,
        baseline: Baseline | None = None,
        current_tables: dict[str, TableProfile] | None = None,
    ) -> DriftReport:
        """Detect drift for this database and, by default, stale its knowledge.

        By default the comparison is against what memory last recorded. A caller
        that keeps its own baseline — the live listener re-reads the catalog every
        few seconds — can pass ``baseline`` as (fingerprint, per-table
        fingerprints, table profiles) to compare against that instead. That
        matters because memory's baseline moves whenever a snapshot is saved: a
        re-exploration landing between two polls would otherwise leave the poller
        seeing a changed fingerprint but an empty diff, reporting a real change
        as no change at all.
        """
        database_id = self.db.database_id
        report = DriftReport(database_id=database_id)

        if current_tables is None:
            current_tables = structural_snapshot(self.db)
        current_prints = {name: t.fingerprint for name, t in current_tables.items()}
        report.current_fingerprint = _combine(current_prints)

        if baseline is not None:
            previous_fingerprint, previous_prints, stored_tables = baseline
        else:
            recorded = self.memory.last_fingerprint(database_id)
            if recorded is None:
                # Nothing to compare against: this is a first sighting, not drift.
                report.changed = False
                return report
            previous_fingerprint, previous_prints = recorded
            # For tables present in both, what *changed* is worked out by
            # comparing the stored snapshot's columns against the live ones.
            stored = self.memory.load_snapshot(database_id)
            stored_tables = (
                {t.qualified_name: t for t in stored.tables} if stored else {}
            )

        report.previous_fingerprint = previous_fingerprint

        if previous_fingerprint == report.current_fingerprint:
            return report

        report.changed = True
        previous_names = set(previous_prints)
        current_names = set(current_prints)

        report.added_tables = sorted(current_names - previous_names)
        report.dropped_tables = sorted(previous_names - current_names)

        for name in sorted(previous_names & current_names):
            if previous_prints.get(name) == current_prints.get(name):
                continue
            live = current_tables[name]
            old = stored_tables.get(name)
            if old is None:
                # We know the table changed but have no detail to diff against.
                report.changed_columns.append(
                    {"table": name, "change": "structure changed", "detail": None}
                )
                continue
            self._diff_table(name, old, live, report)

        if invalidate:
            # A dropped or altered object invalidates knowledge; a purely
            # additive change does not, so added tables/columns are excluded.
            # A dropped table, or a table-wide change such as a new primary
            # key, stales the whole table; a dropped or altered column stales
            # only what mentions that column, so a renamed column (seen as a
            # drop plus an add) leaves the table's other relationships alone.
            # Hypothesis subjects use bare table names, so the schema prefix
            # PostgreSQL puts on qualified names is stripped.
            whole_tables = {_bare(t) for t in report.dropped_tables}
            columns: set[tuple[str, str]] = set()
            for qualified in report.dropped_columns:
                table, column = qualified.rsplit(".", 1)
                columns.add((_bare(table), column))
            for change in report.changed_columns:
                table = _bare(str(change["table"]))
                if change.get("column"):
                    columns.add((table, str(change["column"])))
                else:
                    whole_tables.add(table)
            columns = {c for c in columns if c[0] not in whole_tables}

            stale = self.memory.mark_stale(database_id, sorted(whole_tables))
            stale += self.memory.mark_stale_columns(database_id, sorted(columns))
            report.invalidated_hypotheses = sorted(set(stale))

        return report

    @staticmethod
    def _diff_table(
        name: str, old: TableProfile, live: TableProfile, report: DriftReport
    ) -> None:
        old_cols = {c.name.lower(): c for c in old.columns}
        new_cols = {c.name.lower(): c for c in live.columns}

        for key in sorted(new_cols.keys() - old_cols.keys()):
            report.added_columns.append(f"{name}.{new_cols[key].name}")
        for key in sorted(old_cols.keys() - new_cols.keys()):
            report.dropped_columns.append(f"{name}.{old_cols[key].name}")

        for key in sorted(old_cols.keys() & new_cols.keys()):
            before, after = old_cols[key], new_cols[key]
            changes: list[str] = []
            if (before.data_type or "").lower() != (after.data_type or "").lower():
                changes.append(f"type {before.data_type} -> {after.data_type}")
            if before.nullable != after.nullable:
                changes.append(
                    "became nullable" if after.nullable else "became NOT NULL"
                )
            if before.is_primary_key != after.is_primary_key:
                changes.append(
                    "added to primary key" if after.is_primary_key else "removed from primary key"
                )
            if before.is_unique != after.is_unique:
                changes.append(
                    "gained a unique constraint" if after.is_unique else "lost its unique constraint"
                )
            if changes:
                report.changed_columns.append(
                    {
                        "table": name,
                        "column": after.name,
                        "change": "; ".join(changes),
                        "detail": {
                            "before": {
                                "data_type": before.data_type,
                                "nullable": before.nullable,
                                "is_primary_key": before.is_primary_key,
                                "is_unique": before.is_unique,
                            },
                            "after": {
                                "data_type": after.data_type,
                                "nullable": after.nullable,
                                "is_primary_key": after.is_primary_key,
                                "is_unique": after.is_unique,
                            },
                        },
                    }
                )

        if sorted(c.lower() for c in old.primary_key) != sorted(
            c.lower() for c in live.primary_key
        ):
            report.changed_columns.append(
                {
                    "table": name,
                    "column": None,
                    "change": (
                        f"primary key {old.primary_key or '(none)'} -> "
                        f"{live.primary_key or '(none)'}"
                    ),
                    "detail": None,
                }
            )


def touched_tables(report: DriftReport) -> set[str]:
    """Qualified names of every table a drift report says changed in any way."""
    touched = set(report.added_tables) | set(report.dropped_tables)
    for qualified in report.dropped_columns + report.added_columns:
        touched.add(qualified.rsplit(".", 1)[0])
    for change in report.changed_columns:
        touched.add(str(change["table"]))
    return touched


def apply_schema_changes(
    database: Database,
    memory: Memory,
    snapshot: SchemaSnapshot,
    tables: Iterable[str] | None = None,
    *,
    settings: ExplorationSettings | None = None,
    invalidate: bool = True,
) -> tuple[DriftReport, SchemaSnapshot | None]:
    """Bring ``snapshot`` up to date after DDL, re-exploring only what moved.

    ``tables`` are the qualified names a DDL notification named; ``None``
    compares every table's structure instead (still a catalog read only).
    The structural diff decides what actually changed -- a notification for
    a GRANT or a COMMENT ends here with an unchanged report -- and only those
    tables are re-profiled, with relationships re-inferred around them.

    Returns the drift report and the new snapshot, which has already been
    saved to memory, or ``None`` when nothing structural changed.
    """
    previous = {t.qualified_name: t for t in snapshot.tables}
    if tables is None:
        current = structural_snapshot(database)
    else:
        wanted = {t.lower() for t in tables}
        previous = {k: v for k, v in previous.items() if k.lower() in wanted}
        current = structural_snapshot(database, only={_bare(t) for t in wanted})

    report = DriftDetector(database, memory).check(
        invalidate=invalidate,
        baseline=baseline_from(previous),
        current_tables=current,
    )
    if not report.changed:
        return report, None

    changed = touched_tables(report)
    log.info("%s Re-exploring %s.", report.summary, ", ".join(sorted(changed)))
    refreshed = Explorer(database, settings).refresh(snapshot, changed)
    memory.save_snapshot(refreshed, url=database.url)
    memory.record_snapshot_hypotheses(refreshed)
    return report, refreshed


def _bare(qualified: str) -> str:
    """``public.orders`` -> ``orders``; a bare name passes through."""
    return qualified.rsplit(".", 1)[-1]


def _combine(table_fingerprints: dict[str, str]) -> str:
    import hashlib

    parts = [f"{k.lower()}={v}" for k, v in sorted(table_fingerprints.items())]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:32]


def drift_to_dict(report: DriftReport) -> dict[str, Any]:
    return report.to_dict()
