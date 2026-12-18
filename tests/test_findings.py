"""Regression tests for the accuracy findings (FINDINGS.md, section 5).

One class per finding. Each test pins the behaviour the fix introduced, on a
small purpose-built database, so a later change that reintroduces the defect
fails here rather than quietly moving benchmark numbers.
"""

from __future__ import annotations

import os
import random
import sqlite3
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from argus.agents.explorer import Explorer
from argus.agents.memory import Memory
from argus.agents.sql_usage import analyse_sql, missing_identifier
from argus.config import ExplorationSettings, Settings
from argus.db import Database
from argus.models import (
    EvidenceSource,
    Hypothesis,
    HypothesisKind,
    HypothesisStatus,
    Relationship,
)
from argus.orchestrator import Orchestrator
from argus.values import (
    SQLITE_NORMALIZE_FUNCTION,
    is_canonical,
    normalize_value,
    sql_normalize,
)

from .fixtures import build_sales_db
from .test_argus import StubLLM

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PG_URL = os.getenv("ARGUS_TEST_PG_URL", "postgresql://postgres:postgres@localhost:5432/postgres")


def _build(path: Path, statements: list[str], rows: dict[str, list[tuple]]) -> Path:
    conn = sqlite3.connect(str(path))
    for statement in statements:
        conn.execute(statement)
    for table, data in rows.items():
        if data:
            marks = ",".join("?" for _ in data[0])
            conn.executemany(f"INSERT INTO {table} VALUES ({marks})", data)
    conn.commit()
    conn.close()
    return path


def _explore(path: Path, **settings) -> tuple[set[str], object]:
    database = Database(str(path))
    try:
        snapshot = Explorer(database, ExplorationSettings(**settings), use_declared=False).explore()
    finally:
        database.dispose()
    return {r.key for r in snapshot.relationships}, snapshot


def _postgres_available() -> bool:
    try:
        import psycopg

        with psycopg.connect(PG_URL, connect_timeout=2):
            return True
    except Exception:
        return False


class TestJoinHints:
    """Keys that match only after normalisation carry a join hint for the LLM."""

    def _db(self, tmp_path: Path, child_codes: list[str]) -> Path:
        return _build(
            tmp_path / "hint.sqlite",
            [
                "CREATE TABLE countries (code TEXT PRIMARY KEY, name TEXT)",
                "CREATE TABLE cities (id INTEGER PRIMARY KEY, country_code TEXT)",
            ],
            {
                "countries": [(f"AB{i}", f"country{i}") for i in range(1, 101)],
                "cities": [(i, child_codes[i % len(child_codes)]) for i in range(300)],
            },
        )

    def test_case_mismatch_gets_a_hint_in_the_rendered_schema(self, tmp_path):
        from argus.agents.retriever import SchemaRetriever

        path = self._db(tmp_path, [f"ab{i}" for i in range(1, 51)])
        keys, snapshot = _explore(path)
        rel = next(r for r in snapshot.relationships if r.key == "cities.country_code->countries.code")
        assert "LOWER(TRIM(cities.country_code)) = LOWER(TRIM(countries.code))" in rel.join_hint
        retriever = SchemaRetriever(snapshot)
        assert rel.join_hint in retriever.render_schema(retriever.retrieve("cities per country"))

    def test_exact_match_gets_no_hint(self, tmp_path):
        path = self._db(tmp_path, [f"AB{i}" for i in range(1, 51)])
        keys, snapshot = _explore(path)
        rel = next(r for r in snapshot.relationships if r.key == "cities.country_code->countries.code")
        assert rel.join_hint == ""


# ------------------------------------------------------------------- 5.1


class TestCompositeForeignKeys:
    """A replica of Spider's college_2 composite keys."""

    @staticmethod
    def _college(path: Path) -> Path:
        rnd = random.Random(7)
        courses = [f"C{n:03d}" for n in range(1, 31)]
        sections = []
        for course in courses:
            for sec in ("1", "2"):
                for semester, year in (("Fall", 2009), ("Spring", 2010)):
                    sections.append((course, sec, semester, year, f"bldg{rnd.randint(1, 5)}"))
        takes = []
        for student in range(1, 301):
            for section in rnd.sample(sections, 4):
                takes.append((student, *section[:4], rnd.choice("ABCDF")))
        return _build(
            path,
            [
                "CREATE TABLE course (course_id TEXT PRIMARY KEY, title TEXT)",
                "CREATE TABLE section (course_id TEXT, sec_id TEXT, semester TEXT, "
                "year INTEGER, building TEXT, PRIMARY KEY (course_id, sec_id, semester, year))",
                "CREATE TABLE takes (ID INTEGER, course_id TEXT, sec_id TEXT, semester TEXT, "
                "year INTEGER, grade TEXT, PRIMARY KEY (ID, course_id, sec_id, semester, year))",
            ],
            {
                "course": [(c, f"title {c}") for c in courses],
                "section": sections,
                "takes": takes,
            },
        )

    def test_off_by_default(self):
        assert ExplorationSettings().composite_fks is False

    def test_composite_reference_is_found_column_by_column(self, tmp_path):
        found, snapshot = _explore(self._college(tmp_path / "c.sqlite"), composite_fks=True)
        for column in ("course_id", "sec_id", "semester", "year"):
            assert f"takes.{column}->section.{column}" in found
        rel = next(r for r in snapshot.relationships if r.key == "takes.sec_id->section.sec_id")
        assert rel.inclusion == 1.0
        assert "composite key" in rel.notes

    def test_single_column_search_cannot_see_it(self, tmp_path):
        found, _ = _explore(self._college(tmp_path / "c.sqlite"))
        assert "takes.sec_id->section.sec_id" not in found
        # The single-column edge is unaffected either way.
        assert "takes.course_id->course.course_id" in found or (
            "section.course_id->course.course_id" in found
        )

    def test_peer_tables_sharing_a_key_are_not_linked(self, tmp_path):
        keys = [(c, y) for c in ("north", "south", "east") for y in range(2000, 2010)]
        path = _build(
            tmp_path / "p.sqlite",
            [
                "CREATE TABLE enrollments (campus TEXT, year INTEGER, total INTEGER, "
                "PRIMARY KEY (campus, year))",
                "CREATE TABLE degrees (campus TEXT, year INTEGER, awarded INTEGER, "
                "PRIMARY KEY (campus, year))",
            ],
            {
                "enrollments": [(c, y, 100) for c, y in keys],
                "degrees": [(c, y, 10) for c, y in keys[:-2]],
            },
        )
        found, _ = _explore(path, composite_fks=True)
        assert not any("campus" in k or ".year" in k for k in found), found

    def test_only_the_widest_matching_key_is_reported(self, tmp_path):
        drafts = [(d, n) for d in range(1, 11) for n in (1, 2)]
        copies = [(d, n, c) for d, n in drafts for c in (1, 2, 3)]
        history = [(i, *copies[(i * 7) % len(copies)]) for i in range(40)]
        path = _build(
            tmp_path / "t.sqlite",
            [
                "CREATE TABLE document_drafts (document_id INTEGER, draft_number INTEGER, "
                "PRIMARY KEY (document_id, draft_number))",
                "CREATE TABLE draft_copies (document_id INTEGER, draft_number INTEGER, "
                "copy_number INTEGER, PRIMARY KEY (document_id, draft_number, copy_number))",
                "CREATE TABLE circulation_history (employee_id INTEGER, document_id INTEGER, "
                "draft_number INTEGER, copy_number INTEGER, "
                "PRIMARY KEY (employee_id, document_id, draft_number, copy_number))",
            ],
            {"document_drafts": drafts, "draft_copies": copies, "circulation_history": history},
        )
        found, _ = _explore(path, composite_fks=True)
        assert "circulation_history.copy_number->draft_copies.copy_number" in found
        assert "draft_copies.draft_number->document_drafts.draft_number" in found
        assert not any(
            k.startswith("circulation_history.") and "->document_drafts." in k for k in found
        )

    def test_tuples_that_do_not_exist_in_the_parent_are_rejected(self, tmp_path):
        path = _build(
            tmp_path / "n.sqlite",
            [
                "CREATE TABLE slot (day TEXT, hour INTEGER, room TEXT, PRIMARY KEY (day, hour))",
                "CREATE TABLE booking (booking_id INTEGER PRIMARY KEY, day TEXT, hour INTEGER)",
            ],
            {
                "slot": [(d, h, "r") for d in ("mon", "tue") for h in (9, 10)],
                # Each column on its own is in the parent's domain, but the
                # (day, hour) pairs are not.
                "booking": [(i, d, h) for i, (d, h) in enumerate(
                    [("wed", 9), ("thu", 10), ("fri", 9), ("sat", 10)] * 3
                )],
            },
        )
        found, _ = _explore(path, composite_fks=True)
        assert not any(k.startswith("booking.day->slot") for k in found)


# ------------------------------------------------------------------- 5.2


class TestStableVectorHashing:
    SCRIPT = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from argus.agents.vector_index import _hash_embed;"
        "print(list(_hash_embed(['customer', 'order', 'total']).round(6)))"
    )

    def test_embedding_is_identical_across_processes(self):
        outputs = set()
        for seed in ("1", "2", "3"):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            result = subprocess.run(
                [sys.executable, "-c", self.SCRIPT, str(PROJECT_ROOT)],
                capture_output=True, text=True, env=env, check=True,
            )
            outputs.add(result.stdout.strip())
        assert len(outputs) == 1


# ------------------------------------------------------------- 5.3 / 5.4


class TestSampledParents:
    """Tables above ``full_scan_row_limit`` are profiled from a sample."""

    LIMIT = dict(full_scan_row_limit=100, distinct_sample_limit=50,
                 distinct_sample_fraction=0.01, distinct_sample_max=200)

    def test_unique_in_sample_but_not_overall_is_not_a_parent(self, tmp_path):
        path = _build(
            tmp_path / "u.sqlite",
            [
                "CREATE TABLE events (event_id INTEGER, batch_code TEXT)",
                "CREATE TABLE notes (note_id INTEGER, batch_code TEXT)",
            ],
            {
                # Unique within the first 100 rows, repeated afterwards.
                "events": [(i, f"b{i % 150:04d}") for i in range(600)],
                "notes": [(i, f"b{(i * 7) % 150:04d}") for i in range(300)],
            },
        )
        database = Database(str(path))
        try:
            explorer = Explorer(database, ExplorationSettings(**self.LIMIT), use_declared=False)
            snapshot = explorer.explore()
        finally:
            database.dispose()
        events = snapshot.table("events")
        code = events.column("batch_code")
        assert code.distinct_is_exact and code.distinct_count == 150
        assert code.row_count == 600
        parents = {(t.name, c.name) for t, c in explorer._parent_candidates(snapshot.tables)}
        assert ("events", "batch_code") not in parents
        assert ("events", "event_id") in parents  # genuinely unique: verified, kept
        assert not any(r.parent_table == "events" and r.parent_column == "batch_code"
                       for r in snapshot.relationships)

    def test_density_of_a_sampled_dense_key_is_exact(self, tmp_path):
        path = _build(
            tmp_path / "d.sqlite",
            ["CREATE TABLE big (big_id INTEGER, payload TEXT)"],
            {"big": [(i, "x") for i in range(1, 2001)]},
        )
        database = Database(str(path))
        try:
            explorer = Explorer(database, ExplorationSettings(**self.LIMIT), use_declared=False)
            snapshot = explorer.explore()
            col = snapshot.table("big").column("big_id")
            assert (col.min_value, col.max_value) == ("1", "2000")
            explorer._tables_by_name = {t.name.lower(): t for t in snapshot.tables}
            from argus.agents.explorer import _ColumnSample

            density = explorer._parent_density(col, _ColumnSample(frozenset(), False))
        finally:
            database.dispose()
        # A sample-based estimate would be 100 / 2000 = 0.05.
        assert density == pytest.approx(1.0)


# ------------------------------------------------------------------- 5.5


class TestNormalisationConsistency:
    """The in-memory and in-database inclusion paths must agree."""

    # Large enough a parent sample cap to hold everything in memory, or
    # small enough to force the in-database path.
    IN_MEMORY = dict(distinct_sample_max=100_000)
    IN_DATABASE = dict(distinct_sample_limit=50, distinct_sample_fraction=0.01,
                       distinct_sample_max=200)

    @staticmethod
    def _codes(path: Path, parent_values, child_values, parent_type="TEXT",
               child_type="INTEGER") -> Path:
        return _build(
            path,
            [
                f"CREATE TABLE region (region_code {parent_type}, name TEXT)",
                f"CREATE TABLE store (store_id INTEGER, region_code {child_type})",
            ],
            {
                "region": [(v, f"r{i}") for i, v in enumerate(parent_values)],
                "store": [(i, v) for i, v in enumerate(child_values)],
            },
        )

    @pytest.mark.parametrize("mode", ["IN_MEMORY", "IN_DATABASE"])
    def test_zero_padded_text_matches_integers_on_both_paths(self, tmp_path, mode):
        parent = [f"{n:07d}" for n in range(1, 3001)]  # "0000001", ...
        child = [(n * 13) % 3000 + 1 for n in range(2000)]  # 1 .. 3000 as integers
        path = self._codes(tmp_path / f"{mode}.sqlite", parent, child)
        found, _ = _explore(path, **getattr(self, mode))
        assert "store.region_code->region.region_code" in found

    @pytest.mark.parametrize("mode", ["IN_MEMORY", "IN_DATABASE"])
    def test_case_differences_match_on_both_paths(self, tmp_path, mode):
        parent = [f"RC-{n:05d}-X" for n in range(3000)]
        child = [f"rc-{(n * 7) % 3000:05d}-x" for n in range(2000)]
        path = self._codes(tmp_path / f"{mode}.sqlite", parent, child, child_type="TEXT")
        found, _ = _explore(path, **getattr(self, mode))
        assert "store.region_code->region.region_code" in found

    def test_parent_sample_screen(self, tmp_path):
        from argus.agents.explorer import _ColumnSample
        from argus.models import ColumnProfile

        explorer = Explorer(Database(str(build_sales_db(tmp_path / "s.sqlite"))))
        parent = ColumnProfile(table="p", name="k", data_type="TEXT", nullable=True,
                               distinct_count=100_000, distinct_is_exact=True)
        rnd = random.Random(5)
        universe = [f"k{i}" for i in range(100_000)]
        explorer._samples[parent.qualified_name] = _ColumnSample(
            frozenset(rnd.sample(universe, 20_000)), False, random=True
        )
        included = _ColumnSample(frozenset(rnd.sample(universe, 5_000)), True)
        disjoint = _ColumnSample(frozenset(f"z{i}" for i in range(5_000)), True)
        assert not explorer._implausible(included, parent)
        assert explorer._implausible(disjoint, parent)
        # Never screened on a scan-order (non-random) parent sample.
        explorer._samples[parent.qualified_name].random = False
        assert not explorer._implausible(disjoint, parent)
        explorer.db.dispose()

    def test_long_numeric_codes_do_not_collapse(self):
        # Floats would round both to 1.2345678901234568e16.
        assert normalize_value("12345678901234567") != normalize_value("12345678901234568")
        assert normalize_value(Decimal("12345678901234567")) == "12345678901234567"
        assert normalize_value("12345678901234567") == normalize_value(12345678901234567)

    def test_sqlite_expression_equals_python(self):
        conn = sqlite3.connect(":memory:")
        conn.create_function(SQLITE_NORMALIZE_FUNCTION, 1, normalize_value, deterministic=True)
        conn.execute("CREATE TABLE t (x)")
        rnd = random.Random(3)
        alphabet = "aZ09 .eE+-_é\t"
        values = ["007", "ABC", " abc ", "7.50", "1e3", "nan", "-0", ".5", "", "Émile",
                  7, 7.0, 7.5, None, b"\x01"]
        values += ["".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 6)))
                   for _ in range(500)]
        conn.executemany("INSERT INTO t VALUES (?)", [(v,) for v in values])
        expr = sql_normalize("x", "text", "sqlite")
        for raw, got in conn.execute(f"SELECT x, {expr} FROM t"):
            assert got == normalize_value(raw), raw

    def test_canonical_values(self):
        assert is_canonical(7) and is_canonical("abc") and is_canonical("123")
        assert not is_canonical("007") and not is_canonical("ABC") and not is_canonical(7.0)

    @pytest.mark.skipif(not _postgres_available(), reason="PostgreSQL not reachable")
    def test_postgres_expression_matches_python_on_ascii_and_numbers(self):
        database = Database(PG_URL)
        try:
            expr = sql_normalize("x", "text", database.dialect)
            for value in ["007", "7", "ABC", " abc ", "7.50", "1e3", "-0", ".5", "7.",
                          "12345678901234567", "2020-01-01", "nan", ""]:
                result = database.execute(
                    f"SELECT {expr} FROM (SELECT CAST(:v AS TEXT) AS x) AS t", params={"v": value}
                )
                assert result.ok, result.error
                assert result.rows[0][0] == normalize_value(value), value
        finally:
            database.dispose()


# ------------------------------------------------------------------- 5.6


SCHEMA = {
    "customers": {"customer_id", "name", "region"},
    "orders": {"order_id", "customer_id", "product_id", "total"},
    "products": {"id", "product_id", "name"},
    "order_items": {"order_id", "qty", "product_id"},
}


class TestSqlUsage:
    @pytest.mark.parametrize(
        "sql,expected",
        [
            ("SELECT c.name FROM customers c JOIN orders o ON c.customer_id = o.customer_id",
             {frozenset({("customers", "customer_id"), ("orders", "customer_id")})}),
            ("SELECT name FROM customers JOIN orders USING (customer_id)",
             {frozenset({("customers", "customer_id"), ("orders", "customer_id")})}),
            ("SELECT * FROM orders o WHERE o.order_id IN (SELECT order_id FROM order_items)",
             {frozenset({("orders", "order_id"), ("order_items", "order_id")})}),
            ("SELECT 1 FROM orders o WHERE EXISTS "
             "(SELECT 1 FROM products p WHERE p.id = o.product_id)",
             {frozenset({("orders", "product_id"), ("products", "id")})}),
            ("SELECT name FROM customers, orders "
             "WHERE orders.customer_id = customers.customer_id",
             {frozenset({("customers", "customer_id"), ("orders", "customer_id")})}),
            ("SELECT name FROM customers WHERE customer_id = 3", set()),
            ("SELECT c.name, o.total FROM customers c, orders o", set()),
            # Columns passed through a CTE or derived table are traced back.
            ("WITH x AS (SELECT customer_id FROM orders) "
             "SELECT c.name FROM x JOIN customers c ON x.customer_id = c.customer_id",
             {frozenset({("customers", "customer_id"), ("orders", "customer_id")})}),
            ("SELECT c.name FROM (SELECT o.customer_id AS cid FROM orders o) s "
             "JOIN customers c ON s.cid = c.customer_id",
             {frozenset({("customers", "customer_id"), ("orders", "customer_id")})}),
            ("WITH a AS (SELECT customer_id FROM orders), b AS (SELECT customer_id FROM a) "
             "SELECT c.name FROM b JOIN customers c ON b.customer_id = c.customer_id",
             {frozenset({("customers", "customer_id"), ("orders", "customer_id")})}),
            # A computed column is not a pass-through.
            ("WITH x AS (SELECT COUNT(order_id) AS n FROM orders) "
             "SELECT c.name FROM x JOIN customers c ON x.n = c.customer_id", set()),
        ],
    )
    def test_join_pairs(self, sql, expected):
        usage = analyse_sql(sql, "sqlite", SCHEMA)
        assert usage.parsed
        assert usage.join_pairs == expected

    def test_unparseable_sql(self):
        assert not analyse_sql("SELECT ((( FROM", "sqlite", SCHEMA).parsed

    @pytest.mark.parametrize(
        "error,expected",
        [
            ("no such column: T1.cust_id", ("cust_id", None)),
            ('column "cust_id" does not exist', ("cust_id", None)),
            ("no such table: main.foo", (None, "foo")),
            ('relation "public.foo" does not exist', (None, "foo")),
            ("near \"(\": syntax error", (None, None)),
        ],
    )
    def test_missing_identifier(self, error, expected):
        assert missing_identifier(error) == expected


class TestBeliefLifecycle:
    def test_only_the_joined_relationship_is_confirmed(self, tmp_path):
        settings = Settings()
        settings.state_dir = tmp_path / "state"
        settings.ensure_dirs()
        path = build_sales_db(tmp_path / "o.sqlite")
        # Reads orders and customers, joins on the real key only.
        sql = (
            "SELECT c.customer_name FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id"
        )
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM(sql))
        try:
            orchestrator.connect()
            spurious = Relationship(
                child_table="orders", child_column="order_id",
                parent_table="customers", parent_column="customer_id",
                confidence=0.6, sources=[EvidenceSource.VALUE_OVERLAP],
            )
            orchestrator.snapshot.relationships.append(spurious)
            answer = orchestrator.ask("customer names with orders")
            assert answer.succeeded
            assert "orders.customer_id->customers.customer_id" in answer.confirmed_subjects
            assert spurious.key not in answer.confirmed_subjects
        finally:
            orchestrator.close()

    @staticmethod
    def _belief(confidence: float, status=HypothesisStatus.PROPOSED) -> Hypothesis:
        return Hypothesis(
            database_id="db", kind=HypothesisKind.FOREIGN_KEY, subject="a.x->b.y",
            statement={}, confidence=confidence, status=status,
        )

    def _stored(self, memory: Memory) -> Hypothesis:
        return memory.hypotheses("db")[0]

    def test_refutation_survives_re_exploration(self, tmp_path):
        memory = Memory(tmp_path / "m.sqlite")
        try:
            memory.upsert_hypothesis(self._belief(0.8))
            memory.mark_refuted("db", ["a.x->b.y"])
            memory.upsert_hypothesis(self._belief(0.8))  # re-exploration
            stored = self._stored(memory)
            assert stored.confidence == pytest.approx(0.65)
            memory.mark_refuted("db", ["a.x->b.y"])
            memory.upsert_hypothesis(self._belief(0.8))
            stored = self._stored(memory)
            assert stored.status is HypothesisStatus.REFUTED
            assert stored.confidence == pytest.approx(0.5)
        finally:
            memory.close()

    def test_confirmation_does_not_pin_a_belief_against_weaker_evidence(self, tmp_path):
        memory = Memory(tmp_path / "m.sqlite")
        try:
            memory.upsert_hypothesis(self._belief(0.9))
            memory.mark_confirmed("db", ["a.x->b.y"])
            memory.upsert_hypothesis(self._belief(0.6))  # evidence weakened
            stored = self._stored(memory)
            assert stored.status is HypothesisStatus.CONFIRMED
            assert stored.confidence == pytest.approx(0.62)
        finally:
            memory.close()

    def test_stale_beliefs_are_re_derived_from_fresh_evidence(self, tmp_path):
        memory = Memory(tmp_path / "m.sqlite")
        try:
            memory.upsert_hypothesis(self._belief(0.8))
            memory.mark_refuted("db", ["a.x->b.y"])
            memory.mark_refuted("db", ["a.x->b.y"])
            memory.mark_stale("db", ["a"])
            memory.upsert_hypothesis(self._belief(0.8))
            stored = self._stored(memory)
            assert stored.status is HypothesisStatus.PROPOSED
            assert stored.confidence == pytest.approx(0.8)
        finally:
            memory.close()

    def test_catalog_beliefs_stay_authoritative(self, tmp_path):
        memory = Memory(tmp_path / "m.sqlite")
        try:
            memory.upsert_hypothesis(self._belief(0.99, HypothesisStatus.CONFIRMED))
            memory.mark_refuted("db", ["a.x->b.y"])
            memory.upsert_hypothesis(self._belief(0.99, HypothesisStatus.CONFIRMED))
            stored = self._stored(memory)
            assert stored.status is HypothesisStatus.CONFIRMED
            assert stored.confidence == pytest.approx(0.99)
        finally:
            memory.close()


# ------------------------------------------------------------------- 5.7


class TestReproducibleSampling:
    SMALL = dict(distinct_sample_limit=50, distinct_sample_fraction=0.01, distinct_sample_max=60)

    def test_partial_sample_does_not_depend_on_physical_order(self, tmp_path):
        values = list(range(1, 1001))
        samples = []
        for name, order in (("a", values), ("b", list(reversed(values)))):
            path = _build(tmp_path / f"{name}.sqlite", ["CREATE TABLE t (v INTEGER)"],
                          {"t": [(v,) for v in order]})
            database = Database(str(path))
            try:
                explorer = Explorer(database, ExplorationSettings(**self.SMALL))
                table = explorer._introspect_tables()[0]
                explorer._profile_table(table)
                explorer._sample_column(table, table.columns[0], 60)
                sample = explorer._samples[table.columns[0].qualified_name]
            finally:
                database.dispose()
            assert not sample.exhaustive
            samples.append(sample.values)
        assert samples[0] == samples[1]

    def test_partial_sample_is_not_the_lowest_values(self, tmp_path):
        path = _build(tmp_path / "s.sqlite", ["CREATE TABLE t (v INTEGER)"],
                      {"t": [(v,) for v in range(1, 1001)]})
        database = Database(str(path))
        try:
            explorer = Explorer(database, ExplorationSettings(**self.SMALL))
            table = explorer._introspect_tables()[0]
            explorer._profile_table(table)
            explorer._sample_column(table, table.columns[0], 60)
            values = {int(v) for v in explorer._samples[table.columns[0].qualified_name].values}
        finally:
            database.dispose()
        # Lowest-value sampling would make every child look included in any
        # dense key range that starts at 1; a hash order spreads it out.
        assert max(values) > 500

    def test_in_database_check_samples_in_hash_order_unless_it_fell_back(self, tmp_path):
        from argus.agents.explorer import _ColumnSample

        path = _build(tmp_path / "h.sqlite",
                      ["CREATE TABLE c (v INTEGER)", "CREATE TABLE p (v INTEGER)"],
                      {"c": [(v,) for v in range(1, 1001)], "p": [(v,) for v in range(1, 5001)]})
        database = Database(str(path))
        try:
            explorer = Explorer(database, ExplorationSettings(**self.SMALL))
            child, parent = explorer._introspect_tables()
            for table in (child, parent):
                explorer._profile_table(table)
            pair = (child, child.columns[0], parent, parent.columns[0], 0.5, 1.0)
            seen: list[str] = []
            original = database.execute

            def spy(sql, **kwargs):
                seen.append(sql)
                return original(sql, **kwargs)

            database.execute = spy
            cases = [
                # Complete in memory (sampled as a parent, larger cap) but
                # larger than this check's cap: must still be hash-ordered.
                (_ColumnSample(frozenset({"1"}), True, size=1000), True),
                (_ColumnSample(frozenset({"1"}), False, size=50, random=True), True),
                # The hash-ordered sample timed out and fell back to scan order.
                (_ColumnSample(frozenset({"1"}), False, size=50, random=False), False),
                (_ColumnSample(frozenset({"1"}), True, size=40), False),
            ]
            for sample, hashed in cases:
                seen.clear()
                explorer._db_inclusion(pair, 50, sample)
                assert ("argus_sample_key" in seen[0]) is hashed, sample
        finally:
            database.dispose()

    @pytest.mark.skipif(not _postgres_available(), reason="PostgreSQL not reachable")
    def test_postgres_deterministic_scan_settings_apply(self):
        database = Database(PG_URL)
        try:
            result = database.execute(
                "SELECT current_setting('synchronize_seqscans'), "
                "current_setting('max_parallel_workers_per_gather')",
                deterministic=True,
            )
            assert result.ok, result.error
            assert result.rows[0] == ["off", "0"]
        finally:
            database.dispose()


# --------------------------------------------- audit: views and partitions


class TestViewsAndPartitions:
    def test_views_are_kept_but_never_related(self, tmp_path):
        path = build_sales_db(tmp_path / "v.sqlite")
        conn = sqlite3.connect(str(path))
        conn.execute(
            "CREATE VIEW customer_orders AS SELECT o.order_id, o.customer_id, "
            "c.customer_name FROM orders o JOIN customers c ON c.customer_id = o.customer_id"
        )
        conn.commit()
        conn.close()
        found, snapshot = _explore(path)
        view = snapshot.table("customer_orders")
        assert view is not None and view.is_view
        assert not any("customer_orders" in k for k in found)
        assert "orders.customer_id->customers.customer_id" in found

    def test_is_view_survives_memory_round_trip(self, tmp_path):
        from argus.agents.memory import snapshot_from_dict

        path = build_sales_db(tmp_path / "v.sqlite")
        conn = sqlite3.connect(str(path))
        conn.execute("CREATE VIEW v AS SELECT * FROM customers")
        conn.commit()
        conn.close()
        _, snapshot = _explore(path)
        restored = snapshot_from_dict(snapshot.to_dict())
        assert restored.table("v").is_view and not restored.table("customers").is_view
        # Not part of the structural fingerprint, so no spurious drift.
        assert restored.table("v").fingerprint == snapshot.table("v").fingerprint

    @pytest.mark.skipif(not _postgres_available(), reason="PostgreSQL not reachable")
    def test_postgres_partitions_are_left_out(self):
        from argus.agents.drift import structural_snapshot
        from argus.agents.explorer import catalog_schema, partition_names

        url = PG_URL.rsplit("/", 1)[0] + "/pagila_dl"
        try:
            database = Database(url)
            database.scalar("SELECT 1")
        except Exception:
            pytest.skip("pagila_dl not installed")
        try:
            schema = catalog_schema(database)
            parts = partition_names(database, schema)
            if not parts:
                pytest.skip("no partitions in this database")
            names = {t.name.lower() for t in Explorer(database)._introspect_tables()}
            assert not names & parts
            assert "payment" in names
            assert not {k.rsplit(".", 1)[-1].lower() for k in structural_snapshot(database)} & parts
        finally:
            database.dispose()


# ------------------------------------------------------------------- 5.8


class TestConfigurableScoring:
    def test_weights_come_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("ARGUS_WEIGHT_NAME", "0.5")
        monkeypatch.setenv("ARGUS_PENALTY_SAMPLED", "0.9")
        monkeypatch.setenv("ARGUS_DENSE_FACTOR", "0.4")
        settings = ExplorationSettings()
        assert settings.weight_name == 0.5
        assert settings.penalty_sampled == 0.9
        assert settings.dense_factor == 0.4

    def test_defaults_are_the_calibrated_values(self):
        s = ExplorationSettings()
        assert (s.weight_inclusion, s.weight_name, s.weight_uniqueness, s.weight_type) == (
            0.45, 0.42, 0.08, 0.05
        )
        assert (s.dense_density, s.dense_factor, s.semidense_density, s.semidense_factor) == (
            0.85, 0.5, 0.5, 0.75
        )
        assert (
            s.penalty_surrogate_pk, s.penalty_tiny_domain, s.penalty_sampled,
            s.penalty_self_reference_named, s.penalty_self_reference,
        ) == (0.45, 0.6, 0.95, 0.90, 0.70)

    def test_readme_test_count_is_not_hardcoded_stale(self):
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        assert "187 tests" not in readme

    def test_env_example_documents_every_variable(self):
        example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
        config = (PROJECT_ROOT / "argus" / "config.py").read_text(encoding="utf-8")
        import re

        names = set(re.findall(r'"(ARGUS_[A-Z_]+|DEEPSEEK_[A-Z_]+)"', config))
        missing = sorted(n for n in names if n not in example)
        assert not missing, missing
        assert "sk-" not in example  # never a real key



# ------------------------------------------------------- retrieval (post-audit)


def _hero_db(path: Path) -> Path:
    """A many-to-many schema: superhero <- hero_power -> superpower."""
    return _build(
        path,
        [
            "CREATE TABLE superhero (id INTEGER PRIMARY KEY, superhero_name TEXT)",
            "CREATE TABLE superpower (id INTEGER PRIMARY KEY, power_name TEXT)",
            "CREATE TABLE hero_power (hero_id INTEGER REFERENCES superhero(id), "
            "power_id INTEGER REFERENCES superpower(id))",
            "CREATE TABLE attribute (id INTEGER PRIMARY KEY, attribute_name TEXT)",
        ],
        {
            "superhero": [(i, f"Hero {i}") for i in range(1, 301)],
            "superpower": [(i, f"Power {i}") for i in range(1, 51)],
            "hero_power": [(1 + i % 300, 1 + i % 50) for i in range(600)],
            "attribute": [(1, "Speed"), (2, "Strength")],
        },
    )


class TestRetrievalReach:
    def _retriever(self, tmp_path):
        from argus.agents.retriever import SchemaRetriever

        database = Database(str(_hero_db(tmp_path / "hero.sqlite")))
        try:
            return SchemaRetriever(Explorer(database).explore())
        finally:
            database.dispose()

    def test_expansion_reaches_through_a_link_table(self, tmp_path):
        # "superpowers" seeds superpower; one hop only reaches hero_power,
        # the entity on the far side is two hops away.
        retriever = self._retriever(tmp_path)
        question = "Please list all the superpowers of 3-D Man."
        one_hop = {t.name for t in retriever.retrieve(question, expansion_hops=1).tables}
        default = {t.name for t in retriever.retrieve(question).tables}
        assert "superhero" not in one_hop
        assert {"superpower", "hero_power", "superhero"} <= default

    def test_hint_is_scored_with_the_question(self, tmp_path):
        retriever = self._retriever(tmp_path)
        question = "How fast is the quickest one?"
        hint = "fast refers to attribute_name = 'Speed'"
        plain = retriever.retrieve(question, expansion_hops=0)
        hinted = retriever.retrieve(question, hint=hint, expansion_hops=0)
        # Without the hint nothing matches (the seed is only the fallback).
        assert retriever.score_tables(question)["attribute"] == 0.0
        assert retriever.score_tables(f"{question} {hint}")["attribute"] == 1.0
        assert plain.question == question and hinted.seed_tables == ["attribute"]
        assert hinted.question == question  # the hint is not part of the question

    def test_orchestrator_passes_the_hint_to_retrieval(self, tmp_path):
        settings = Settings()
        settings.state_dir = tmp_path / "state"
        settings.ensure_dirs()
        path = _hero_db(tmp_path / "hero.sqlite")
        orchestrator = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT attribute_name FROM attribute")
        )
        try:
            orchestrator.connect()
            answer = orchestrator.ask(
                "How fast is the quickest one?",
                hint="fast refers to attribute_name = 'Speed'",
            )
            assert "attribute" in answer.context.seed_tables
        finally:
            orchestrator.close()
