"""Push-based drift detection: targeted refresh, the listener, and its fallback.

The SQLite tests drive the same code paths the PostgreSQL listener does, by
calling the listener's callback directly. The end-to-end PostgreSQL test runs
only when ARGUS_TEST_PG_URL points at a server where the test may create and
drop a scratch database (a superuser URL, e.g.
postgresql://postgres:postgres@localhost:5432/postgres).
"""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from pathlib import Path

import pytest

from argus.agents.drift import DriftDetector, apply_schema_changes
from argus.agents.drift_listener import (
    SchemaChange,
    libpq_dsn,
    setup_sql,
    uninstall_sql,
)
from argus.agents.explorer import Explorer
from argus.agents.memory import Memory
from argus.config import Settings
from argus.db import Database
from argus.models import Hypothesis, HypothesisKind, HypothesisStatus
from argus.orchestrator import Orchestrator

from .fixtures import build_sales_db
from .test_argus import StubLLM


@pytest.fixture
def memory(tmp_path: Path) -> Memory:
    store = Memory(tmp_path / "memory.sqlite")
    yield store
    store.close()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    config = Settings()
    config.state_dir = tmp_path / "state"
    config.ensure_dirs()
    return config


def _explored(path: Path, memory: Memory):
    database = Database(str(path))
    snapshot = Explorer(database).explore()
    memory.save_snapshot(snapshot, url=database.url)
    memory.record_snapshot_hypotheses(snapshot)
    return database, snapshot


def _ddl(path: Path, *statements: str) -> None:
    conn = sqlite3.connect(str(path))
    try:
        for sql in statements:
            conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


# ------------------------------------------------------------- payloads


class TestSchemaChange:
    def test_parses_trigger_payload(self):
        change = SchemaChange.from_payload(
            '{"event": "ddl_command_end", "tag": "ALTER TABLE", '
            '"schema": "public", "table": "orders"}'
        )
        assert change == SchemaChange("ddl_command_end", "ALTER TABLE", "public", "orders")

    def test_null_table_means_unknown(self):
        change = SchemaChange.from_payload(
            '{"event": "sql_drop", "tag": "DROP INDEX", "schema": "public", "table": null}'
        )
        assert change.table is None

    def test_bare_tag_from_old_trigger_is_tolerated(self):
        change = SchemaChange.from_payload("CREATE TABLE")
        assert change.tag == "CREATE TABLE" and change.table is None

    def test_libpq_dsn_drops_the_sqlalchemy_driver(self):
        dsn = libpq_dsn("postgresql+psycopg2://u:p@localhost:5432/olist")
        assert dsn == "postgresql://u:p@localhost:5432/olist"

    def test_setup_sql_never_ships_inside_argus_runtime_paths(self):
        # The SQL exists for an administrator; ARGUS only reads it to print it.
        assert "CREATE EVENT TRIGGER argus_ddl_end" in setup_sql()
        assert "CREATE EVENT TRIGGER argus_sql_drop" in setup_sql()
        assert "DROP EVENT TRIGGER IF EXISTS argus_ddl_end" in uninstall_sql()


# ---------------------------------------------------------- memory staling


class TestPreciseStaling:
    def _hyp(self, memory: Memory, subject: str) -> None:
        memory.upsert_hypothesis(
            Hypothesis(
                database_id="db", kind=HypothesisKind.FOREIGN_KEY, subject=subject,
                statement={}, confidence=0.9,
            )
        )

    def test_only_the_named_table_goes_stale(self, memory):
        for subject in (
            "order",                              # primary key of `order`
            "order.id",                           # a column of `order`
            "order_items.order_id->order.id",     # parent side
            "orders.customer_id->customers.id",   # a different table
            "orders",
            "border.x",
        ):
            self._hyp(memory, subject)

        memory.mark_stale("db", ["order"])

        stale = {h.subject for h in memory.hypotheses("db", status=HypothesisStatus.STALE)}
        assert stale == {"order", "order.id", "order_items.order_id->order.id"}

    def test_underscore_is_not_a_wildcard(self, memory):
        self._hyp(memory, "orderXitems.id")
        memory.mark_stale("db", ["order_items"])
        assert memory.hypotheses("db", status=HypothesisStatus.STALE) == []

    def test_only_the_named_column_goes_stale(self, memory):
        for subject in (
            "orders",                               # primary key of `orders`
            "orders.customer_id",                   # the column itself
            "orders.customer_id->customers.id",     # child side
            "returns.order_ref->orders.customer_id",  # parent side
            "orders.store_id->stores.id",           # another column's link
            "orders.customer_id_old",               # a longer column name
        ):
            self._hyp(memory, subject)

        memory.mark_stale_columns("db", [("orders", "customer_id")])

        stale = {h.subject for h in memory.hypotheses("db", status=HypothesisStatus.STALE)}
        assert stale == {
            "orders.customer_id",
            "orders.customer_id->customers.id",
            "returns.order_ref->orders.customer_id",
        }

    def test_dropping_one_column_keeps_the_tables_other_links(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "col.sqlite")
        database, snapshot = _explored(path, memory)
        try:
            links = {r.key for r in snapshot.relationships if r.child_table == "order_items"}
            assert links == {
                "order_items.order_id->orders.order_id",
                "order_items.product_id->products.product_id",
            }
            with sqlite3.connect(path) as conn:
                conn.execute("ALTER TABLE order_items DROP COLUMN product_id")
            DriftDetector(database, memory).check()
        finally:
            database.dispose()

        stale = {h.subject for h in memory.hypotheses(snapshot.database_id, status=HypothesisStatus.STALE)}
        assert "order_items.product_id->products.product_id" in stale
        assert "order_items.order_id->orders.order_id" not in stale


# ---------------------------------------------------------- targeted refresh


class TestApplySchemaChanges:
    def test_added_column_re_explores_only_that_table(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "t.sqlite")
        database, snapshot = _explored(path, memory)
        try:
            _ddl(path, "ALTER TABLE customers ADD COLUMN loyalty INTEGER")
            database.dispose()

            report, refreshed = apply_schema_changes(database, memory, snapshot, {"customers"})

            assert report.changed
            assert report.added_columns == ["customers.loyalty"]
            assert refreshed is not None
            assert refreshed.table("customers").column("loyalty") is not None
            # Untouched tables are carried over from memory, not re-profiled.
            assert refreshed.table("orders") is snapshot.table("orders")
            assert refreshed.table("customers") is not snapshot.table("customers")
            # Relationships around the unchanged part of the schema survive.
            keys = {r.key for r in refreshed.relationships}
            assert "order_items.order_id->orders.order_id" in keys
            # Memory now holds the refreshed snapshot as its baseline.
            assert memory.load_snapshot(database.database_id).fingerprint == refreshed.fingerprint
        finally:
            database.dispose()

    def test_notification_without_structural_change_is_a_no_op(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "t.sqlite")
        database, snapshot = _explored(path, memory)
        try:
            # e.g. a GRANT or COMMENT: the trigger fires, the structure is the same.
            report, refreshed = apply_schema_changes(database, memory, snapshot, {"orders"})
            assert not report.changed
            assert refreshed is None
        finally:
            database.dispose()

    def test_dropped_table_takes_its_relationships_and_knowledge_with_it(
        self, tmp_path, memory
    ):
        path = build_sales_db(tmp_path / "t.sqlite")
        database, snapshot = _explored(path, memory)
        try:
            _ddl(path, "DROP TABLE regions")
            database.dispose()

            report, refreshed = apply_schema_changes(database, memory, snapshot, {"regions"})

            assert report.dropped_tables == ["regions"]
            assert refreshed.table("regions") is None
            assert not any(
                "regions" in (r.child_table, r.parent_table) for r in refreshed.relationships
            )
            stale = memory.hypotheses(snapshot.database_id, status=HypothesisStatus.STALE)
            assert stale and all("regions" in h.subject for h in stale)
        finally:
            database.dispose()

    def test_new_table_gets_its_relationships_inferred(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "t.sqlite")
        database, snapshot = _explored(path, memory)
        try:
            _ddl(
                path,
                "CREATE TABLE shipments (shipment_id INTEGER PRIMARY KEY, order_id INTEGER)",
                "INSERT INTO shipments (order_id) SELECT order_id FROM orders",
            )
            database.dispose()

            report, refreshed = apply_schema_changes(database, memory, snapshot, {"shipments"})

            assert report.added_tables == ["shipments"]
            assert refreshed.table("shipments").row_count > 0
            assert "shipments.order_id->orders.order_id" in {
                r.key for r in refreshed.relationships
            }
        finally:
            database.dispose()

    def test_unnamed_change_diffs_every_table(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "t.sqlite")
        database, snapshot = _explored(path, memory)
        try:
            _ddl(path, "ALTER TABLE products ADD COLUMN weight REAL")
            database.dispose()

            report, refreshed = apply_schema_changes(database, memory, snapshot, None)

            assert report.added_columns == ["products.weight"]
            assert refreshed.table("customers") is snapshot.table("customers")
        finally:
            database.dispose()


# ------------------------------------------------------ orchestrator wiring


class _FakeListener:
    def __init__(self, healthy: bool) -> None:
        self.healthy = healthy

    def stop(self) -> None:
        pass


class TestOrchestratorLiveMode:
    def test_healthy_listener_replaces_the_per_question_check(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM("SELECT 1 AS x"))
        try:
            orchestrator.connect()
            orchestrator._listener = _FakeListener(healthy=True)

            _ddl(path, "ALTER TABLE customers ADD COLUMN loyalty INTEGER")

            # No notification has arrived, so the question does not read the
            # catalog and does not see the change.
            answer = orchestrator.ask("anything")
            assert answer.drift is None
            assert answer.trace["nodes"][0]["note"].startswith("live listener")
            assert orchestrator.snapshot.table("customers").column("loyalty") is None

            # The notification arrives: only customers is re-explored.
            orders_before = orchestrator.snapshot.table("orders")
            orchestrator._on_schema_change(
                [SchemaChange("ddl_command_end", "ALTER TABLE", None, "customers")]
            )
            assert orchestrator.snapshot.table("customers").column("loyalty") is not None
            assert orchestrator.snapshot.table("orders") is orders_before

            # The next answer reports what was applied, once.
            answer = orchestrator.ask("anything")
            assert answer.drift is not None and "customers.loyalty" in answer.drift.added_columns
            assert orchestrator.ask("anything").drift is None
        finally:
            orchestrator.close()

    def test_unhealthy_listener_falls_back_to_the_per_question_check(
        self, tmp_path, settings
    ):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM("SELECT 1 AS x"))
        try:
            orchestrator.connect()
            orchestrator._listener = _FakeListener(healthy=False)
            assert orchestrator.drift_status["mode"] == "per_question"

            _ddl(path, "ALTER TABLE customers ADD COLUMN loyalty INTEGER")

            answer = orchestrator.ask("anything")
            assert answer.drift is not None and answer.drift.changed
            assert orchestrator.snapshot.table("customers").column("loyalty") is not None
        finally:
            orchestrator.close()

    def test_sqlite_stays_on_the_per_question_check(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM("SELECT 1 AS x"))
        try:
            outcome = orchestrator.connect()
            assert outcome["drift_mode"]["mode"] == "per_question"
            assert orchestrator._listener is None
        finally:
            orchestrator.close()


# ------------------------------------------------------ live PostgreSQL


PG_ADMIN_URL = os.getenv("ARGUS_TEST_PG_URL")


@pytest.mark.skipif(not PG_ADMIN_URL, reason="set ARGUS_TEST_PG_URL to run")
class TestPostgresEndToEnd:
    @pytest.fixture
    def pg(self):
        """A scratch database with the triggers installed, as an admin would."""
        psycopg = pytest.importorskip("psycopg")
        from sqlalchemy.engine import make_url

        name = f"argus_drift_{uuid.uuid4().hex[:8]}"
        admin = psycopg.connect(libpq_dsn(PG_ADMIN_URL), autocommit=True)
        admin.execute(f'CREATE DATABASE "{name}"')
        url = make_url(PG_ADMIN_URL).set(database=name).render_as_string(hide_password=False)
        with psycopg.connect(libpq_dsn(url), autocommit=True) as setup:
            setup.execute(
                "CREATE TABLE customers (customer_id int PRIMARY KEY, name text);"
                "CREATE TABLE orders (order_id int PRIMARY KEY, customer_id int, total numeric);"
                "INSERT INTO customers SELECT g, 'c' || g FROM generate_series(1, 50) g;"
                "INSERT INTO orders SELECT g, 1 + g % 50, g FROM generate_series(1, 200) g;"
            )
        try:
            yield url, psycopg
        finally:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            admin.close()

    def _admin(self, psycopg, url, sql):
        with psycopg.connect(libpq_dsn(url), autocommit=True) as conn:
            conn.execute(sql)

    def _wait_for(self, predicate, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.1)
        return False

    def test_without_triggers_it_falls_back(self, pg, settings):
        url, _ = pg
        orchestrator = Orchestrator(url, settings=settings, llm=StubLLM("SELECT 1 AS x"))
        try:
            outcome = orchestrator.connect()
            assert outcome["drift_mode"]["mode"] == "per_question"
            assert "not installed" in outcome["drift_mode"]["reason"]
        finally:
            orchestrator.close()

    def test_ddl_is_pushed_and_only_the_touched_table_is_re_explored(self, pg, settings):
        url, psycopg = pg
        self._admin(psycopg, url, setup_sql())

        events = []
        orchestrator = Orchestrator(
            url, settings=settings, llm=StubLLM("SELECT 1 AS x"), on_drift=events.append
        )
        try:
            outcome = orchestrator.connect()
            assert outcome["drift_mode"]["mode"] == "listener"
            assert orchestrator.listening
            customers_before = orchestrator.snapshot.table("customers")

            self._admin(psycopg, url, "ALTER TABLE orders ADD COLUMN status text")
            assert self._wait_for(
                lambda: orchestrator.snapshot.table("orders").column("status") is not None
            )
            assert orchestrator.snapshot.table("customers") is customers_before
            assert any(
                c["table"] == "orders" for e in events for c in e["changes"]
            )

            answer = orchestrator.ask("anything")
            assert answer.trace["nodes"][0]["note"].startswith("live listener")
            assert answer.drift is not None
            assert "public.orders.status" in answer.drift.added_columns

            # A drop arrives through the sql_drop trigger.
            self._admin(psycopg, url, "ALTER TABLE orders DROP COLUMN total")
            assert self._wait_for(
                lambda: orchestrator.snapshot.table("orders").column("total") is None
            )
            stale = orchestrator.memory.hypotheses(
                orchestrator.database_id, status=HypothesisStatus.STALE
            )
            assert all(h.subject.startswith("orders") or "->orders." in h.subject for h in stale)
        finally:
            orchestrator.close()
