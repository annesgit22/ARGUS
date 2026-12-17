"""Test suite for ARGUS.

The deterministic agents are the ones that carry correctness risk, so they get
the most coverage: identifier analysis, foreign-key inference (both recall and
precision), the schema graph, persistent memory, drift detection, retrieval,
the read-only guard, and the pipeline runner. SQL generation is tested against
a stub client so the suite runs offline with no API key.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from argus.agents.drift import DriftDetector, structural_snapshot
from argus.agents.explorer import (
    Explorer,
    fingerprint_table,
    inclusion_evidence_factor,
    integer_density,
    normalize_value,
    type_family,
    types_compatible,
)
from argus.agents.generator import SQLGenerator
from argus.agents.llm import LLMResponse, extract_code_block, extract_json
from argus.agents.memory import Memory
from argus.agents.naming import (
    is_key_like,
    name_similarity,
    normalize_tokens,
    singularize,
    tokenize,
)
from argus.agents.retriever import SchemaRetriever, question_tokens
from argus.agents.schema_graph import SchemaGraph, edge_weight
from argus.benchmarks.evaluate import declared_foreign_keys, results_match
from argus.benchmarks.loader import parse_examples
from argus.config import ExplorationSettings, Settings
from argus.db import (
    Database,
    UnsafeQueryError,
    apply_row_limit,
    assert_read_only,
    build_url,
    database_id_for,
)
from argus.models import HypothesisKind, HypothesisStatus
from argus.orchestrator import Orchestrator
from argus.pipeline import END, PipelineError, StateGraph

from .fixtures import EXPECTED_RELATIONSHIPS, apply_drift, build_sales_db
from .spider_fixtures import SPIDER_DATABASES, build_spider_db


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def sales_db(tmp_path: Path) -> Database:
    path = build_sales_db(tmp_path / "sales.sqlite", documented=False)
    database = Database(str(path))
    yield database
    database.dispose()


@pytest.fixture
def documented_db(tmp_path: Path) -> Database:
    path = build_sales_db(tmp_path / "documented.sqlite", documented=True)
    database = Database(str(path))
    yield database
    database.dispose()


@pytest.fixture
def snapshot(sales_db: Database):
    return Explorer(sales_db).explore()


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


class StubLLM:
    """A scripted LLM: returns each queued SQL string in turn."""

    available = True
    model = "stub"

    def __init__(self, *sqls: str, reasoning: str = "stub reasoning") -> None:
        self.sqls = list(sqls) or [""]
        self.reasoning = reasoning
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse:
        sql = self.sqls[min(len(self.calls), len(self.sqls) - 1)]
        self.calls.append((system, user))
        return LLMResponse(
            text=json.dumps(
                {
                    "sql": sql,
                    "reasoning": self.reasoning,
                    "tables_used": ["customers", "orders"],
                    "join_path": "customers -> orders",
                    "assumptions": [],
                    "confidence": 0.9,
                }
            ),
            model="stub",
        )


# ------------------------------------------------------------------- naming


class TestNaming:
    @pytest.mark.parametrize(
        "identifier,expected",
        [
            ("customer_id", ("customer", "id")),
            ("customerID", ("customer", "id")),
            ("CustomerID", ("customer", "id")),
            ("SINGER_IN_CONCERT", ("singer", "in", "concert")),
            ("CDSCode", ("cds", "code")),
            ("has-pet", ("has", "pet")),
            ("column1", ("column", "1")),
            ("", ()),
        ],
    )
    def test_tokenize(self, identifier, expected):
        assert tokenize(identifier) == expected

    @pytest.mark.parametrize(
        "word,expected",
        [
            ("customers", "customer"),
            ("categories", "category"),
            ("boxes", "box"),
            ("address", "address"),  # -ss must not be stripped
            ("status", "status"),    # -us must not be stripped
            ("people", "person"),
            ("id", "id"),            # too short to touch
        ],
    )
    def test_singularize(self, word, expected):
        assert singularize(word) == expected

    def test_normalize_tokens_singularises(self):
        assert normalize_tokens("Customers") == ("customer",)

    @pytest.mark.parametrize(
        "column,expected",
        [("customer_id", True), ("PetID", True), ("region_code", True),
         ("customer_name", False), ("price", False)],
    )
    def test_is_key_like(self, column, expected):
        assert is_key_like(column) is expected

    def test_strong_match_when_column_names_parent(self):
        assert name_similarity("orders", "customer_id", "customers", "customer_id") == 1.0

    def test_unrelated_keys_score_low(self):
        # Both are keys, but "manager" says nothing about "customer".
        score = name_similarity("employees", "manager_id", "customers", "customer_id")
        assert score <= 0.2

    def test_bare_id_columns_carry_no_signal(self):
        # Two tables that both call their key "id" tell us nothing.
        assert name_similarity("a", "id", "b", "id") <= 0.35

    def test_self_reference_idiom_recognised(self):
        score = name_similarity("employees", "manager_id", "employees", "employee_id")
        assert score >= 0.85

    def test_shared_suffix_without_table_agreement(self):
        # Spider's network_1: Friend.student_id -> Highschooler.ID. Sharing
        # only "id" is no naming signal; the value overlap has to decide (the
        # benchmark still finds this link). Scoring it 0.55 produced links
        # such as BIRD's posts.acceptedanswerid -> posthistory.id.
        assert name_similarity("Friend", "student_id", "Highschooler", "ID") < 0.2
        assert name_similarity("posts", "AcceptedAnswerId", "postHistory", "Id") < 0.2

    def test_link_to_prefix_names_the_parent(self):
        # BIRD's student_club: attendance.link_to_event -> event.event_id
        assert name_similarity("attendance", "link_to_event", "event", "event_id") >= 0.8

    def test_numbered_slot_names_the_parent(self):
        # BIRD's european_football_2: Match.home_player_1 -> Player.player_api_id
        assert name_similarity("Match", "home_player_1", "Player", "player_api_id") >= 0.8
        # ...but not the slot's coordinate column.
        assert name_similarity("Match", "home_player_X1", "Player", "id") < 0.2

    def test_shared_suffix_with_a_word_inside_the_table_name(self):
        # BIRD's superhero: hero_power.hero_id -> superhero.id
        score = name_similarity("hero_power", "hero_id", "superhero", "id")
        assert 0.4 <= score <= 0.7

    def test_own_table_prefix_is_discounted(self):
        # customers.customer_name should not look like a reference to anything.
        score = name_similarity("customers", "customer_name", "products", "product_name")
        assert score < 0.5


# ------------------------------------------------------------------- typing


class TestTypes:
    @pytest.mark.parametrize(
        "declared,family",
        [
            ("INTEGER", "integer"), ("BIGINT", "integer"), ("VARCHAR(50)", "text"),
            ("TEXT", "text"), ("REAL", "real"), ("NUMERIC(10,2)", "real"),
            ("BOOLEAN", "boolean"), ("TIMESTAMP WITHOUT TIME ZONE", "datetime"),
            ("DATE", "date"), ("TIME", "time"), ("BLOB", "blob"), ("", "unknown"),
        ],
    )
    def test_type_family(self, declared, family):
        assert type_family(declared) == family

    def test_timestamp_is_datetime_not_time(self):
        # "TIMESTAMP" contains "time"; the ordering of the checks must handle it.
        assert type_family("TIMESTAMP") == "datetime"

    def test_blob_is_incompatible_with_everything(self):
        assert not types_compatible("blob", "text")
        assert not types_compatible("text", "blob")

    def test_numeric_and_text_may_reference_each_other(self):
        assert types_compatible("integer", "text")

    @pytest.mark.parametrize(
        "value,expected",
        [
            (1, "1"), (1.0, "1"), ("1", "1"), ("007", "7"), (True, "1"),
            (None, None), ("", None), ("  ", None), (b"\x00", None),
            ("Hello", "hello"), (" Mixed Case ", "mixed case"),
        ],
    )
    def test_normalize_value(self, value, expected):
        assert normalize_value(value) == expected


class TestCoincidenceCorrection:
    def test_dense_integer_range_has_density_one(self):
        assert integer_density(frozenset({"1", "2", "3", "4"})) == 1.0

    def test_sparse_identifiers_have_low_density(self):
        assert integer_density(frozenset({"1000", "5000", "9000"})) < 0.01

    def test_text_values_have_no_density(self):
        assert integer_density(frozenset({"EU", "NA"})) is None

    def test_dense_parent_discounts_inclusion(self):
        child = frozenset({"1", "2", "3"})
        parent = frozenset({"1", "2", "3", "4", "5", "6"})
        assert inclusion_evidence_factor(child, parent) == 0.5

    def test_text_parent_keeps_full_weight(self):
        child = frozenset({"EU", "NA"})
        parent = frozenset({"EU", "NA", "APAC"})
        assert inclusion_evidence_factor(child, parent) == 1.0


# ----------------------------------------------------------------- explorer


class TestExplorer:
    def test_finds_every_table(self, snapshot):
        assert set(snapshot.table_names) == {
            "customers", "employees", "order_items", "orders", "products", "regions",
        }

    def test_profiles_row_counts(self, snapshot):
        assert snapshot.table("customers").row_count == 8
        assert snapshot.table("orders").row_count == 15

    def test_profiles_column_statistics(self, snapshot):
        tier = snapshot.table("customers").column("tier")
        assert tier.distinct_count == 3
        assert tier.distinct_is_exact
        assert tier.example_values

    def test_detects_primary_keys(self, snapshot):
        assert snapshot.table("customers").primary_key == ["customer_id"]

    def test_detects_unique_constraints(self, snapshot):
        assert snapshot.table("customers").column("email").is_unique

    def test_null_counting(self, snapshot):
        manager = snapshot.table("employees").column("manager_id")
        assert manager.null_count == 1  # the one employee with no manager

    def test_infers_all_expected_relationships(self, snapshot):
        found = {r.key for r in snapshot.relationships}
        assert EXPECTED_RELATIONSHIPS <= found

    def test_produces_no_false_relationships(self, snapshot):
        found = {r.key for r in snapshot.relationships}
        assert found == EXPECTED_RELATIONSHIPS

    def test_inferred_relationships_carry_evidence(self, snapshot):
        for rel in snapshot.relationships:
            assert rel.inclusion is not None
            assert rel.name_similarity is not None
            assert rel.notes

    def test_declared_keys_are_read_and_marked(self, documented_db):
        snapshot = Explorer(documented_db).explore()
        found = {r.key for r in snapshot.relationships}
        assert found == EXPECTED_RELATIONSHIPS
        assert all(r.declared for r in snapshot.relationships)
        assert all(r.confidence >= 0.99 for r in snapshot.relationships)

    def test_declared_beats_inferred_for_the_same_column(self, documented_db):
        snapshot = Explorer(documented_db).explore()
        by_key = {r.key: r for r in snapshot.relationships}
        assert by_key["orders.customer_id->customers.customer_id"].declared

    @pytest.mark.parametrize("name", sorted(SPIDER_DATABASES))
    def test_spider_replicas(self, name, tmp_path):
        path = build_spider_db(name, tmp_path)
        database = Database(str(path))
        try:
            snapshot = Explorer(database).explore()
        finally:
            database.dispose()
        found = {r.key for r in snapshot.relationships}
        expected = SPIDER_DATABASES[name][2]
        assert found == expected, (
            f"{name}: missed {sorted(expected - found)}, "
            f"spurious {sorted(found - expected)}"
        )

    def test_empty_database_does_not_crash(self, tmp_path):
        path = tmp_path / "empty.sqlite"
        sqlite3.connect(str(path)).close()
        database = Database(str(path))
        try:
            snapshot = Explorer(database).explore()
        finally:
            database.dispose()
        assert snapshot.tables == []
        assert snapshot.relationships == []

    def test_table_with_no_rows(self, tmp_path):
        path = tmp_path / "novalues.sqlite"
        conn = sqlite3.connect(str(path))
        conn.execute("CREATE TABLE a (id INTEGER PRIMARY KEY, name TEXT)")
        conn.commit()
        conn.close()
        database = Database(str(path))
        try:
            snapshot = Explorer(database).explore()
        finally:
            database.dispose()
        assert snapshot.table("a").row_count == 0


class TestLargeTableInference:
    """Relationships whose parent is too large to hold in memory.

    The sample limits are shrunk so a few thousand rows exercise the same
    paths as a production-sized table.
    """

    SETTINGS = dict(distinct_sample_limit=50, distinct_sample_fraction=0.01, distinct_sample_max=200)

    @staticmethod
    def _explore(tmp_path, build, **settings) -> set[str]:
        path = tmp_path / "large.sqlite"
        conn = sqlite3.connect(str(path))
        build(conn)
        conn.commit()
        conn.close()
        database = Database(str(path))
        try:
            snapshot = Explorer(database, ExplorationSettings(**settings)).explore()
        finally:
            database.dispose()
        return {r.key for r in snapshot.relationships}

    def test_parent_larger_than_the_sample_is_still_found(self, tmp_path):
        # Two independent 200-value slices of a 3,000-value key barely
        # overlap; the child sample must be checked against the whole parent.
        def build(conn):
            conn.execute("CREATE TABLE customers (customer_id TEXT, name TEXT)")
            conn.execute("CREATE TABLE orders (order_id TEXT, customer_id TEXT)")
            conn.executemany(
                "INSERT INTO customers VALUES (?, ?)",
                [(f"c{i:05x}", f"name {i}") for i in range(3000)],
            )
            conn.executemany(
                "INSERT INTO orders VALUES (?, ?)",
                [(f"o{i:05x}", f"c{(i * 7919) % 3000:05x}") for i in range(3000)],
            )

        found = self._explore(tmp_path, build, **self.SETTINGS)
        assert "orders.customer_id->customers.customer_id" in found

    def test_one_to_one_pair_points_at_the_owning_table(self, tmp_path):
        # Identical value sets in both directions: the table named after the
        # column is the parent.
        def build(conn):
            conn.execute("CREATE TABLE orders (order_id TEXT, customer_id TEXT)")
            conn.execute("CREATE TABLE customers (customer_id TEXT, city TEXT)")
            conn.executemany(
                "INSERT INTO orders VALUES (?, ?)",
                [(f"o{i:04x}", f"c{i:04x}") for i in range(500)],
            )
            conn.executemany(
                "INSERT INTO customers VALUES (?, ?)",
                [(f"c{i:04x}", f"city {i % 40}") for i in range(500)],
            )

        found = self._explore(tmp_path, build)
        assert "orders.customer_id->customers.customer_id" in found
        assert "customers.customer_id->orders.customer_id" not in found

    def test_orphaned_child_values_do_not_block_inference(self, tmp_path):
        # 100 categories referenced, 95 of them present in the lookup table:
        # the child domain is larger than the parent's but still 95% included.
        def build(conn):
            conn.execute("CREATE TABLE categories (category_code TEXT, label TEXT)")
            conn.execute("CREATE TABLE products (product_id TEXT, category_code TEXT)")
            conn.executemany(
                "INSERT INTO categories VALUES (?, ?)",
                [(f"cat{i:03d}", f"label {i}") for i in range(95)],
            )
            conn.executemany(
                "INSERT INTO products VALUES (?, ?)",
                [(f"p{i:05d}", f"cat{i % 100:03d}") for i in range(2000)],
            )

        found = self._explore(tmp_path, build)
        assert "products.category_code->categories.category_code" in found


# ------------------------------------------------------------- fingerprints


class TestFingerprints:
    def test_stable_across_runs(self, sales_db):
        first = Explorer(sales_db).explore()
        second = Explorer(sales_db).explore()
        assert first.fingerprint == second.fingerprint

    def test_ignores_row_content(self, tmp_path):
        path = build_sales_db(tmp_path / "rows.sqlite")
        database = Database(str(path))
        before = Explorer(database).explore().fingerprint
        database.dispose()

        conn = sqlite3.connect(str(path))
        conn.execute("INSERT INTO customers VALUES (99,'New Person','n@x.com','UK','gold')")
        conn.commit()
        conn.close()

        database = Database(str(path))
        after = Explorer(database).explore().fingerprint
        database.dispose()
        assert before == after, "inserting rows must not read as schema drift"

    def test_changes_when_a_column_is_added(self, tmp_path):
        path = build_sales_db(tmp_path / "alter.sqlite")
        database = Database(str(path))
        before = Explorer(database).explore().fingerprint
        database.dispose()

        conn = sqlite3.connect(str(path))
        conn.execute("ALTER TABLE customers ADD COLUMN loyalty INTEGER")
        conn.commit()
        conn.close()

        database = Database(str(path))
        after = Explorer(database).explore().fingerprint
        database.dispose()
        assert before != after

    def test_table_fingerprint_is_order_independent(self, snapshot):
        table = snapshot.table("customers")
        first = fingerprint_table(table)
        table.columns.reverse()
        assert fingerprint_table(table) == first


# ------------------------------------------------------------- schema graph


class TestSchemaGraph:
    def test_edge_weight_prefers_confident_relationships(self):
        assert edge_weight(0.99) < edge_weight(0.60)

    def test_all_tables_become_nodes(self, snapshot):
        graph = SchemaGraph(snapshot)
        assert set(graph.tables) == set(snapshot.table_names)

    def test_direct_join_path(self, snapshot):
        path = SchemaGraph(snapshot).join_path("orders", "customers")
        assert path is not None
        assert path.tables == ["orders", "customers"]

    def test_multi_hop_join_path(self, snapshot):
        path = SchemaGraph(snapshot).join_path("customers", "products")
        assert path is not None
        assert path.tables == ["customers", "orders", "order_items", "products"]
        assert path.confidence < 1.0

    def test_no_path_between_disconnected_groups(self, snapshot):
        assert SchemaGraph(snapshot).join_path("customers", "regions") is None

    def test_bridge_finds_intermediate_tables(self, snapshot):
        bridges = SchemaGraph(snapshot).bridge(["customers", "products"])
        assert "orders" in bridges and "order_items" in bridges

    def test_expand_walks_one_hop(self, snapshot):
        expanded = SchemaGraph(snapshot).expand(["customers"], hops=1)
        assert "orders" in expanded

    def test_expand_respects_the_table_cap(self, snapshot):
        assert len(SchemaGraph(snapshot).expand(["customers"], hops=3, max_tables=2)) <= 2

    def test_components_are_reported(self, snapshot):
        components = SchemaGraph(snapshot).components()
        assert len(components) == 2

    def test_self_reference_is_not_an_edge(self, snapshot):
        graph = SchemaGraph(snapshot)
        # employees.manager_id -> employees.employee_id must not become a
        # self-loop that would corrupt path finding.
        assert not graph.graph.has_edge("employees", "employees")
        assert graph.graph.nodes["employees"].get("self_references")

    def test_to_dict_is_json_serialisable(self, snapshot):
        json.dumps(SchemaGraph(snapshot).to_dict())

    def test_unknown_table_is_handled(self, snapshot):
        graph = SchemaGraph(snapshot)
        assert graph.join_path("nope", "customers") is None
        assert graph.neighbours("nope") == []


# -------------------------------------------------------------- retrieval


class TestRetriever:
    def test_question_tokens_drop_stopwords(self):
        tokens = question_tokens("How many customers are there?")
        assert "customer" in tokens
        assert "how" not in tokens and "many" not in tokens

    def test_names_the_obvious_table(self, snapshot):
        context = SchemaRetriever(snapshot).retrieve("How many customers are there?")
        assert "customers" in context.seed_tables

    def test_pulls_in_the_bridge_table(self, snapshot):
        context = SchemaRetriever(snapshot).retrieve(
            "Which customers bought which products?", max_tables=6
        )
        names = [t.name for t in context.tables]
        assert "orders" in names and "order_items" in names

    def test_respects_the_table_cap(self, snapshot):
        context = SchemaRetriever(snapshot).retrieve("orders and customers", max_tables=2)
        assert len(context.tables) <= 2

    def test_matches_on_cell_values(self, snapshot):
        # "Europe" appears only in regions.region_name, never in a table or
        # column name -- so this can only be found by indexing values.
        context = SchemaRetriever(snapshot).retrieve("Which employees work in Europe?")
        assert "regions" in [t.name for t in context.tables]

    def test_falls_back_when_nothing_matches(self, snapshot):
        context = SchemaRetriever(snapshot).retrieve("zzzz qqqq wwww")
        assert context.tables, "must return something usable rather than nothing"

    def test_rendered_schema_contains_names_and_relationships(self, snapshot):
        retriever = SchemaRetriever(snapshot)
        context = retriever.retrieve("How many orders per customer?")
        rendered = retriever.render_schema(context)
        assert "TABLE orders" in rendered
        assert "customer_id" in rendered
        assert "RELATIONSHIPS" in rendered

    def test_scores_are_normalised(self, snapshot):
        scores = SchemaRetriever(snapshot).score_tables("customers")
        assert max(scores.values()) == pytest.approx(1.0)


# ---------------------------------------------------------------- read-only


class TestReadOnlyGuard:
    @pytest.mark.parametrize(
        "sql",
        [
            "SELECT 1",
            "SELECT * FROM customers WHERE tier = 'gold'",
            "WITH x AS (SELECT 1 AS n) SELECT n FROM x",
            "SELECT a FROM t1 UNION SELECT b FROM t2",
        ],
    )
    def test_allows_selects(self, sql):
        assert assert_read_only(sql) is not None

    @pytest.mark.parametrize(
        "sql",
        [
            "DROP TABLE customers",
            "DELETE FROM customers",
            "UPDATE customers SET tier = 'gold'",
            "INSERT INTO customers VALUES (1)",
            "CREATE TABLE x (a INT)",
            "ALTER TABLE customers ADD COLUMN x INT",
            "SELECT 1; DROP TABLE customers",
            "ATTACH DATABASE 'x.db' AS x",
            "PRAGMA writable_schema = 1",
            "",
            "   ",
        ],
    )
    def test_rejects_everything_else(self, sql):
        with pytest.raises(UnsafeQueryError):
            assert_read_only(sql)

    def test_rejects_a_write_hidden_in_a_cte(self):
        with pytest.raises(UnsafeQueryError):
            assert_read_only(
                "WITH d AS (DELETE FROM customers RETURNING *) SELECT * FROM d",
                "postgres",
            )

    def test_write_attempt_leaves_the_database_untouched(self, sales_db):
        result = sales_db.execute("DROP TABLE customers")
        assert not result.ok
        assert result.error_type == "UnsafeQueryError"
        assert sales_db.scalar("SELECT COUNT(*) FROM customers") == 8

    def test_connection_is_opened_read_only(self, sales_db):
        # Even with the parser bypassed, the connection itself must refuse.
        result = sales_db.execute(
            "DELETE FROM customers", enforce_read_only=False
        )
        assert not result.ok
        assert sales_db.scalar("SELECT COUNT(*) FROM customers") == 8


class TestQueryExecution:
    def test_row_limit_truncates(self, sales_db):
        result = sales_db.execute("SELECT * FROM orders", row_limit=3)
        assert result.row_count == 3
        assert result.truncated

    def test_errors_are_captured_not_raised(self, sales_db):
        result = sales_db.execute("SELECT nope FROM customers")
        assert not result.ok
        assert "nope" in (result.error or "")

    def test_apply_row_limit_adds_a_limit(self):
        assert "LIMIT 5" in apply_row_limit("SELECT * FROM t", 5).upper()

    def test_apply_row_limit_keeps_a_smaller_one(self):
        assert "LIMIT 2" in apply_row_limit("SELECT * FROM t LIMIT 2", 5).upper()

    def test_build_url_rejects_a_missing_file(self):
        with pytest.raises(FileNotFoundError):
            build_url("/no/such/file.sqlite")

    def test_build_url_normalises_the_postgres_scheme(self):
        assert build_url("postgres://u:p@h/db").startswith("postgresql://")

    def test_database_id_from_a_file_path(self, tmp_path):
        path = build_sales_db(tmp_path / "my_db.sqlite")
        assert database_id_for(build_url(str(path))) == "my_db"

    def test_non_utf8_bytes_do_not_break_reads(self, tmp_path):
        # Spider databases contain latin-1 bytes; the driver must not raise.
        path = tmp_path / "bytes.sqlite"
        conn = sqlite3.connect(str(path))
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO t VALUES (1, CAST(X'43616665CC' AS TEXT))")
        conn.commit()
        conn.close()
        database = Database(str(path))
        try:
            result = database.execute("SELECT name FROM t")
            assert result.ok
        finally:
            database.dispose()


# ------------------------------------------------------------------- memory


class TestMemory:
    def test_snapshot_round_trip(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        reloaded = memory.load_snapshot(snapshot.database_id)
        assert reloaded is not None
        assert reloaded.table_names == snapshot.table_names
        assert reloaded.fingerprint == snapshot.fingerprint
        assert len(reloaded.relationships) == len(snapshot.relationships)
        assert reloaded.table("customers").column("email").is_unique

    def test_unknown_database_returns_none(self, memory):
        assert memory.load_snapshot("nothing") is None

    def test_hypotheses_are_written(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        written = memory.record_snapshot_hypotheses(snapshot)
        assert written > 0
        fks = memory.hypotheses(snapshot.database_id, kind=HypothesisKind.FOREIGN_KEY)
        assert {h.subject for h in fks} == EXPECTED_RELATIONSHIPS

    def test_upsert_is_idempotent(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        first = len(memory.hypotheses(snapshot.database_id))
        memory.record_snapshot_hypotheses(snapshot)
        assert len(memory.hypotheses(snapshot.database_id)) == first

    def test_confirmation_raises_confidence(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        subject = "orders.customer_id->customers.customer_id"
        before = next(h for h in memory.hypotheses(snapshot.database_id) if h.subject == subject)
        memory.mark_confirmed(snapshot.database_id, [subject])
        after = next(h for h in memory.hypotheses(snapshot.database_id) if h.subject == subject)
        assert after.status is HypothesisStatus.CONFIRMED
        assert after.confidence > before.confidence
        assert after.confirmations == 1

    def test_one_refutation_decays_but_does_not_condemn(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        subject = "orders.customer_id->customers.customer_id"
        memory.mark_refuted(snapshot.database_id, [subject])
        found = next(h for h in memory.hypotheses(snapshot.database_id) if h.subject == subject)
        assert found.status is not HypothesisStatus.REFUTED
        assert found.refutations == 1

    def test_two_refutations_condemn(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        subject = "orders.customer_id->customers.customer_id"
        memory.mark_refuted(snapshot.database_id, [subject])
        memory.mark_refuted(snapshot.database_id, [subject])
        found = next(h for h in memory.hypotheses(snapshot.database_id) if h.subject == subject)
        assert found.status is HypothesisStatus.REFUTED

    def test_re_exploration_does_not_downgrade_a_confirmed_belief(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        subject = "orders.customer_id->customers.customer_id"
        memory.mark_confirmed(snapshot.database_id, [subject])
        memory.record_snapshot_hypotheses(snapshot)
        found = next(h for h in memory.hypotheses(snapshot.database_id) if h.subject == subject)
        assert found.status is HypothesisStatus.CONFIRMED

    def test_filtering(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        fks = memory.hypotheses(snapshot.database_id, kind=HypothesisKind.FOREIGN_KEY)
        assert all(h.kind is HypothesisKind.FOREIGN_KEY for h in fks)
        high = memory.hypotheses(snapshot.database_id, min_confidence=0.9)
        assert all(h.confidence >= 0.9 for h in high)

    def test_query_log(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.log_query(snapshot.database_id, "q?", "SELECT 1", True, tables_used=["a"])
        memory.log_query(snapshot.database_id, "r?", None, False, error="boom")
        recent = memory.recent_queries(snapshot.database_id)
        assert len(recent) == 2
        assert recent[0]["question"] == "r?"  # newest first
        stats = memory.stats(snapshot.database_id)
        assert stats["queries_run"] == 2 and stats["queries_succeeded"] == 1

    def test_forget_clears_everything(self, memory, snapshot):
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        memory.forget_database(snapshot.database_id)
        assert memory.load_snapshot(snapshot.database_id) is None
        assert memory.hypotheses(snapshot.database_id) == []


# -------------------------------------------------------------------- drift


class TestDrift:
    def test_first_sighting_is_not_drift(self, sales_db, memory):
        report = DriftDetector(sales_db, memory).check()
        assert not report.changed

    def test_unchanged_schema_reports_no_drift(self, sales_db, memory, snapshot):
        memory.save_snapshot(snapshot)
        assert not DriftDetector(sales_db, memory).check().changed

    def test_inserting_rows_is_not_drift(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "d.sqlite")
        database = Database(str(path))
        memory.save_snapshot(Explorer(database).explore())
        database.dispose()

        conn = sqlite3.connect(str(path))
        conn.execute("INSERT INTO customers VALUES (77,'X','x@x.com','UK','gold')")
        conn.commit()
        conn.close()

        database = Database(str(path))
        try:
            assert not DriftDetector(database, memory).check().changed
        finally:
            database.dispose()

    def test_detects_every_kind_of_change(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "drift.sqlite")
        database = Database(str(path))
        snapshot = Explorer(database).explore()
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        database.dispose()

        apply_drift(path)

        database = Database(str(path))
        try:
            report = DriftDetector(database, memory).check()
        finally:
            database.dispose()

        assert report.changed
        assert report.added_tables == ["shipments"]
        assert report.dropped_tables == ["regions"]
        assert "customers.loyalty_points" in report.added_columns
        assert "products.category" in report.dropped_columns
        assert "products.product_category" in report.added_columns

    def test_drift_marks_affected_hypotheses_stale(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "stale.sqlite")
        database = Database(str(path))
        snapshot = Explorer(database).explore()
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        database.dispose()

        apply_drift(path)
        database = Database(str(path))
        try:
            report = DriftDetector(database, memory).check()
        finally:
            database.dispose()

        assert report.invalidated_hypotheses
        stale = memory.hypotheses(snapshot.database_id, status=HypothesisStatus.STALE)
        assert any("region" in h.subject.lower() for h in stale)

    def test_dry_run_leaves_memory_alone(self, tmp_path, memory):
        path = build_sales_db(tmp_path / "dry.sqlite")
        database = Database(str(path))
        snapshot = Explorer(database).explore()
        memory.save_snapshot(snapshot)
        memory.record_snapshot_hypotheses(snapshot)
        database.dispose()

        apply_drift(path)
        database = Database(str(path))
        try:
            report = DriftDetector(database, memory).check(invalidate=False)
        finally:
            database.dispose()

        assert report.changed
        assert report.invalidated_hypotheses == []
        assert memory.hypotheses(snapshot.database_id, status=HypothesisStatus.STALE) == []

    def test_structural_snapshot_ignores_row_data(self, sales_db):
        tables = structural_snapshot(sales_db)
        assert "customers" in tables
        assert all(t.row_count == 0 for t in tables.values())


# ----------------------------------------------------------------- pipeline


class TestPipeline:
    def test_runs_nodes_in_order(self):
        seen: list[str] = []
        graph = StateGraph()
        graph.add_node("a", lambda s: seen.append("a"))
        graph.add_node("b", lambda s: seen.append("b"))
        graph.set_entry_point("a").add_edge("a", "b").add_edge("b", END)
        graph.run({})
        assert seen == ["a", "b"]

    def test_merges_state_updates(self):
        graph = StateGraph()
        graph.add_node("a", lambda s: {"x": 1})
        graph.add_node("b", lambda s: {"y": s["x"] + 1})
        graph.set_entry_point("a").add_edge("a", "b").add_edge("b", END)
        state, _ = graph.run({})
        assert state["x"] == 1 and state["y"] == 2

    def test_conditional_routing(self):
        graph = StateGraph()
        graph.add_node("start", lambda s: {})
        graph.add_node("left", lambda s: {"went": "left"})
        graph.add_node("right", lambda s: {"went": "right"})
        graph.set_entry_point("start")
        graph.add_conditional_edge(
            "start", lambda s: s["route"], {"l": "left", "r": "right"}
        )
        graph.add_edge("left", END)
        graph.add_edge("right", END)
        assert graph.run({"route": "r"})[0]["went"] == "right"
        assert graph.run({"route": "l"})[0]["went"] == "left"

    def test_a_failing_node_stops_the_run_without_raising(self):
        def boom(state):
            raise ValueError("kaboom")

        graph = StateGraph()
        graph.add_node("a", boom)
        graph.add_node("b", lambda s: {"reached": True})
        graph.set_entry_point("a").add_edge("a", "b").add_edge("b", END)
        state, trace = graph.run({})
        assert "kaboom" in state["error"]
        assert "reached" not in state
        assert trace.failed_node == "a"

    def test_cycles_are_bounded(self):
        graph = StateGraph()
        graph.add_node("a", lambda s: {})
        graph.set_entry_point("a").add_edge("a", "a")
        state, _ = graph.run({}, max_steps=5)
        assert "exceeded" in state["error"]

    def test_malformed_graphs_are_rejected(self):
        graph = StateGraph()
        graph.add_node("a", lambda s: {})
        with pytest.raises(PipelineError):
            graph.add_edge("a", "missing")
        with pytest.raises(PipelineError):
            graph.add_node("a", lambda s: {})
        with pytest.raises(PipelineError):
            StateGraph().run({})

    def test_describe_lists_nodes_and_edges(self):
        graph = StateGraph("g")
        graph.add_node("a", lambda s: {})
        graph.set_entry_point("a").add_edge("a", END)
        described = graph.describe()
        assert described["entry_point"] == "a"
        assert {"source": "a", "target": END, "condition": None} in described["edges"]


# ------------------------------------------------------------------ parsing


class TestLLMParsing:
    def test_extracts_a_fenced_block(self):
        assert extract_code_block("```sql\nSELECT 1\n```") == "SELECT 1"

    def test_returns_plain_text_unchanged(self):
        assert extract_code_block("SELECT 1") == "SELECT 1"

    def test_parses_plain_json(self):
        assert extract_json('{"sql": "SELECT 1"}')["sql"] == "SELECT 1"

    def test_parses_json_wrapped_in_prose(self):
        text = 'Here you go:\n{"sql": "SELECT 1", "confidence": 0.9}\nHope that helps.'
        assert extract_json(text)["confidence"] == 0.9

    def test_handles_braces_inside_strings(self):
        assert extract_json('{"sql": "SELECT \'{\' AS x"}')["sql"] == "SELECT '{' AS x"

    def test_returns_empty_on_garbage(self):
        assert extract_json("not json at all") == {}


# ------------------------------------------------------------- orchestrator


class TestOrchestrator:
    def test_cold_connect_explores(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM())
        try:
            result = orchestrator.connect()
            assert result["explored"] and not result["reused_memory"]
            assert result["snapshot"]["table_count"] == 6
        finally:
            orchestrator.close()

    def test_warm_connect_reuses_memory(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        first = Orchestrator(str(path), settings=settings, llm=StubLLM())
        first.connect()
        first.close()

        second = Orchestrator(str(path), settings=settings, llm=StubLLM())
        try:
            result = second.connect()
            assert result["reused_memory"] and not result["explored"]
        finally:
            second.close()

    def test_force_explore_ignores_memory(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        first = Orchestrator(str(path), settings=settings, llm=StubLLM())
        first.connect()
        first.close()

        second = Orchestrator(str(path), settings=settings, llm=StubLLM())
        try:
            assert second.connect(force_explore=True)["explored"]
        finally:
            second.close()

    def test_connect_detects_drift_and_re_explores(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        first = Orchestrator(str(path), settings=settings, llm=StubLLM("SELECT 1"))
        first.connect()
        first.close()

        conn = sqlite3.connect(str(path))
        conn.execute("ALTER TABLE customers ADD COLUMN loyalty INTEGER")
        conn.commit()
        conn.close()

        second = Orchestrator(str(path), settings=settings, llm=StubLLM("SELECT 1"))
        try:
            result = second.connect()
            # Memory existed, but it was not reusable: the schema had moved.
            assert result["drift"]["changed"] is True
            assert result["explored"] is True
            assert result["reused_memory"] is False
            assert second.snapshot.table("customers").column("loyalty") is not None
        finally:
            second.close()

    def test_mid_session_drift_is_caught_before_the_next_question(
        self, tmp_path, settings
    ):
        """The schema changes while a session is already open.

        This is what makes persistent memory safe to trust: the drift_check
        node re-reads the catalog before every question, so knowledge cached
        at connect time cannot go quietly stale.
        """
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT 1 AS x")
        )
        try:
            orchestrator.connect()
            assert orchestrator.snapshot.table("customers").column("loyalty") is None

            # Someone runs a migration behind our back.
            conn = sqlite3.connect(str(path))
            conn.execute("ALTER TABLE customers ADD COLUMN loyalty INTEGER")
            conn.commit()
            conn.close()

            answer = orchestrator.ask("anything")
            assert answer.drift is not None and answer.drift.changed
            assert "customers.loyalty" in answer.drift.added_columns
            # Knowledge was rebuilt before the question was answered.
            assert orchestrator.snapshot.table("customers").column("loyalty") is not None
        finally:
            orchestrator.close()

    def test_drift_check_can_be_skipped_for_benchmark_runs(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT 1 AS x")
        )
        try:
            orchestrator.connect()
            answer = orchestrator.ask("anything", skip_drift_check=True)
            assert answer.drift is None
            assert answer.trace["nodes"][0]["note"] == "skipped"
        finally:
            orchestrator.close()

    def test_successful_answer(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        sql = (
            "SELECT c.customer_name, COUNT(o.order_id) AS n "
            "FROM customers c JOIN orders o ON c.customer_id = o.customer_id "
            "GROUP BY c.customer_id, c.customer_name HAVING COUNT(o.order_id) > 3"
        )
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM(sql))
        try:
            orchestrator.connect()
            answer = orchestrator.ask("Which customers placed more than 3 orders?")
            assert answer.succeeded
            assert answer.row_count == 2
            assert 0 < answer.confidence <= 1
            assert answer.confirmed_subjects
        finally:
            orchestrator.close()

    def test_self_correction_after_a_bad_column(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        bad = "SELECT nope FROM customers"
        good = "SELECT customer_name FROM customers"
        llm = StubLLM(bad, good)
        orchestrator = Orchestrator(str(path), settings=settings, llm=llm)
        try:
            orchestrator.connect()
            answer = orchestrator.ask("List customer names")
            assert answer.succeeded
            assert len(answer.attempts) == 2
            assert not answer.attempts[0].succeeded
            # The repair prompt must carry the database's own error message.
            assert "nope" in llm.calls[1][1]
        finally:
            orchestrator.close()

    def test_gives_up_after_the_attempt_budget(self, tmp_path, settings):
        settings.max_correction_attempts = 2
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT nope FROM customers")
        )
        try:
            orchestrator.connect()
            answer = orchestrator.ask("List customer names")
            assert not answer.succeeded
            assert len(answer.attempts) == 2
            assert answer.error
        finally:
            orchestrator.close()

    def test_a_write_attempt_is_blocked_end_to_end(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(
            str(path), settings=settings, llm=StubLLM("DROP TABLE customers")
        )
        try:
            orchestrator.connect()
            answer = orchestrator.ask("delete all the customers")
            assert not answer.succeeded
            assert "retrieval-only" in (answer.error or "")
            assert orchestrator.db.scalar("SELECT COUNT(*) FROM customers") == 8
        finally:
            orchestrator.close()

    def test_schema_errors_refute_but_syntax_errors_do_not(self, tmp_path, settings):
        settings.max_correction_attempts = 1
        path = build_sales_db(tmp_path / "o.sqlite")

        # A believed join whose column turns out not to exist is refuted.
        from argus.models import EvidenceSource, Relationship

        believed = Relationship(
            child_table="orders", child_column="cust_ref",
            parent_table="customers", parent_column="customer_id",
            confidence=0.7, sources=[EvidenceSource.NAME_MATCH],
        )
        schema_error = Orchestrator(
            str(path), settings=settings,
            llm=StubLLM(
                "SELECT c.customer_name FROM orders o "
                "JOIN customers c ON o.cust_ref = c.customer_id"
            ),
        )
        try:
            schema_error.connect()
            schema_error.snapshot.relationships.append(believed)
            answer = schema_error.ask("list the customers")
            assert not answer.succeeded
            assert answer.refuted_subjects == [believed.key], (
                "a 'no such column' failure on a believed join implicates that join"
            )
        finally:
            schema_error.close()

        # A bad column outside any join implicates no stored belief.
        unrelated = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT nope FROM customers")
        )
        try:
            unrelated.connect()
            answer = unrelated.ask("list the customers")
            assert not answer.succeeded
            assert answer.refuted_subjects == []
        finally:
            unrelated.close()

        timeout_like = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT ((( FROM customers")
        )
        try:
            timeout_like.connect()
            answer = timeout_like.ask("list the customers")
            assert not answer.succeeded
            assert answer.refuted_subjects == [], (
                "a syntax error says nothing about whether a relationship is real"
            )
        finally:
            timeout_like.close()

    def test_trace_records_every_node(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(
            str(path), settings=settings, llm=StubLLM("SELECT 1 AS x")
        )
        try:
            orchestrator.connect()
            answer = orchestrator.ask("anything")
            nodes = [n["node"] for n in answer.trace["nodes"]]
            assert nodes == ["drift_check", "retrieve", "generate", "reflect"]
        finally:
            orchestrator.close()

    def test_knowledge_report_is_serialisable(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM())
        try:
            orchestrator.connect()
            json.dumps(orchestrator.knowledge_report(), default=str)
        finally:
            orchestrator.close()

    def test_explain_relationship(self, tmp_path, settings):
        path = build_sales_db(tmp_path / "o.sqlite")
        orchestrator = Orchestrator(str(path), settings=settings, llm=StubLLM())
        try:
            orchestrator.connect()
            found = orchestrator.explain_relationship(
                "orders.customer_id->customers.customer_id"
            )
            assert found is not None
            assert found["relationship"]["inclusion"] == 1.0
            assert orchestrator.explain_relationship("nope->nope") is None
        finally:
            orchestrator.close()


# --------------------------------------------------------------- benchmarks


class TestBenchmarks:
    def test_reads_declared_keys_as_ground_truth(self, documented_db):
        truth = declared_foreign_keys(documented_db)
        assert "orders.customer_id->customers.customer_id" in truth
        assert len(truth) == len(EXPECTED_RELATIONSHIPS)

    def test_parses_the_spider_format(self):
        examples = parse_examples(
            [{"db_id": "concert_singer", "question": "How many singers?",
              "query": "SELECT count(*) FROM singer"}]
        )
        assert examples[0].gold_sql == "SELECT count(*) FROM singer"

    def test_parses_the_bird_format(self):
        examples = parse_examples(
            [{"db_id": "california_schools", "question": "How many schools?",
              "SQL": "SELECT count(*) FROM schools", "evidence": "a hint",
              "difficulty": "simple"}]
        )
        assert examples[0].gold_sql == "SELECT count(*) FROM schools"
        assert examples[0].evidence == "a hint"
        assert examples[0].difficulty == "simple"

    def test_skips_malformed_entries(self):
        assert parse_examples([{"question": "no db id"}, "not a dict", {}]) == []

    def test_unwraps_a_wrapper_object(self):
        payload = {"data": [{"db_id": "d", "question": "q", "query": "SELECT 1"}]}
        assert len(parse_examples(payload)) == 1

    @pytest.mark.parametrize(
        "predicted,gold,expected",
        [
            ([[1, "a"]], [[1, "a"]], True),
            ([[1, "a"]], [["a", 1]], True),           # column order may differ
            ([[1], [2]], [[2], [1]], True),           # row order may differ
            ([[1.0]], [[1]], True),                   # 1.0 == 1
            ([["1"]], [[1]], True),                   # "1" == 1
            ([[1]], [[2]], False),
            ([[1]], [[1], [2]], False),
            ([], [], True),
            ([[1, 2]], [[1]], False),                 # different width
        ],
    )
    def test_result_matching(self, predicted, gold, expected):
        assert results_match(predicted, gold) is expected

    def test_ordered_comparison_respects_row_order(self):
        assert not results_match([[1], [2]], [[2], [1]], ordered=True)


# ------------------------------------------------------------------ web api


class TestWebAPI:
    def test_endpoints_respond(self, tmp_path, monkeypatch):
        from fastapi.testclient import TestClient

        monkeypatch.setenv("ARGUS_STATE_DIR", str(tmp_path / "state"))
        import argus.config as config

        config.get_settings(refresh=True)

        from argus.web import app as web_app
        import importlib

        importlib.reload(web_app)
        client = TestClient(web_app.app)

        assert client.get("/").status_code == 200
        status = client.get("/api/status").json()
        assert status["connected"] is False
        # Endpoints that need a connection must say so rather than crash.
        assert client.get("/api/schema").status_code == 409
        assert client.get("/api/graph").status_code == 409
        assert client.post("/api/ask", json={"question": "hi"}).status_code == 409

    def test_connect_and_query_flow(self, tmp_path, monkeypatch):
        import time

        from fastapi.testclient import TestClient

        monkeypatch.setenv("ARGUS_STATE_DIR", str(tmp_path / "state"))
        import argus.config as config

        config.get_settings(refresh=True)

        from argus.web import app as web_app
        import importlib

        importlib.reload(web_app)
        client = TestClient(web_app.app)

        path = build_sales_db(tmp_path / "web.sqlite")
        assert client.post("/api/connect", json={"target": str(path)}).status_code == 200

        for _ in range(200):
            job = client.get("/api/progress").json()
            if not job["running"]:
                break
            time.sleep(0.05)
        assert job["error"] is None, job

        schema = client.get("/api/schema").json()
        assert schema["table_count"] == 6

        graph = client.get("/api/graph").json()
        assert len(graph["nodes"]) == 6

        knowledge = client.get("/api/knowledge").json()
        assert knowledge["stats"]["total_hypotheses"] > 0

        drift = client.get("/api/drift").json()
        assert drift["changed"] is False

        run = client.post("/api/sql", json={"sql": "SELECT COUNT(*) FROM customers"}).json()
        assert run["ok"] and run["rows"][0][0] == 8

        blocked = client.post("/api/sql", json={"sql": "DROP TABLE customers"}).json()
        assert not blocked["ok"]

        evidence = client.get(
            "/api/relationship",
            params={"key": "orders.customer_id->customers.customer_id"},
        )
        assert evidence.status_code == 200
        assert client.get("/api/relationship", params={"key": "nope"}).status_code == 404
