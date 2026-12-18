"""The edge cases from argus_edge_cases.py, run end to end through DeepSeek.

Each scenario builds a small SQLite database (the same shapes as the
deterministic suite), asks ARGUS a question whose right answer depends on the
edge case, and compares the result with gold SQL using the benchmark's own
results_match. "Database changes" scenarios let ARGUS explore first, then
change the database, then ask -- so drift detection and re-exploration run
for real (the drift check is not skipped).

Usage (from the ARGUS folder):  python bench/e2e_edge_cases.py OUT.jsonl
"""
import json
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.getcwd())  # run from the ARGUS folder
from argus.benchmarks.evaluate import results_match
from argus.config import get_settings
from argus.orchestrator import Orchestrator

TMP = Path(tempfile.mkdtemp())
N = range(1, 101)
VALS = [1 + i % 60 for i in range(300)]


def build(name, script, rows=()):
    path = TMP / f"{name}.sqlite"
    con = sqlite3.connect(path)
    con.executescript(script)
    for sql, data in rows:
        con.executemany(sql, data)
    con.commit()
    con.close()
    return path


def mutate(path, script):
    con = sqlite3.connect(path)
    con.executescript(script)
    con.commit()
    con.close()


CUST = "create table customers(id integer primary key, name text);"
CUST_ROWS = ("insert into customers values(?,?)", [(i, f"c{i}") for i in N])


def orders(name, values, coltype="integer", col="customer_id"):
    return build(
        name,
        CUST + f"create table orders(order_id integer primary key, {col} {coltype});",
        [CUST_ROWS, ("insert into orders values(?,?)", list(enumerate(values, 1000)))],
    )


def shop(name):
    return build(
        name,
        CUST
        + "create table stores(id integer primary key, city text);"
        "create table orders(order_id integer primary key, customer_id integer, store_id integer, note text);",
        [CUST_ROWS,
         ("insert into stores values(?,?)", [(i, "k") for i in range(1, 41)]),
         ("insert into orders values(?,?,?,?)", [(i, 1 + i % 60, 1 + i % 30, "n") for i in range(300)])],
    )


PER_CUSTOMER = "For each customer name, how many orders did they place? Return the customer name and the order count."


def gold_per_customer(col="customer_id", table="customers", cast=False):
    on = f"CAST(o.{col} AS INTEGER) = c.id" if cast else f"o.{col} = c.id"
    return f"SELECT c.name, COUNT(*) FROM orders o JOIN {table} c ON {on} GROUP BY c.name"


def buyer_db():
    ids = [10007 + 7919 * i for i in N]
    return build(
        "buyer",
        "create table customers(id integer primary key, name text);"
        "create table orders(order_id integer primary key, buyer integer);",
        [("insert into customers values(?,?)", [(c, f"c{c}") for c in ids]),
         ("insert into orders values(?,?)", [(i, ids[i % 60]) for i in range(300)])],
    )


def case_db():
    return build(
        "case",
        "create table countries(code text primary key, name text);"
        "create table cities(id integer primary key, country_code text);",
        [("insert into countries values(?,?)", [(f"AB{i}", f"country{i}") for i in N]),
         ("insert into cities values(?,?)", [(i, f"ab{1 + i % 50}") for i in range(300)])],
    )


def self_db():
    return build(
        "self",
        "create table employees(id integer primary key, name text, manager_id integer);",
        [("insert into employees values(?,?,?)", [(i, f"e{i}", None if i == 1 else 1 + i // 5) for i in N])],
    )


def two_db():
    return build(
        "two",
        "create table users(id integer primary key, name text);"
        "create table messages(id integer primary key, sender_id integer, receiver_id integer);",
        [("insert into users values(?,?)", [(i, f"u{i}") for i in N]),
         # every user sends and receives at least one message, so "for each
         # user" has one right answer with or without zero-count rows
         ("insert into messages values(?,?,?)", [(i, 1 + i % 100, 1 + (i * 7) % 100) for i in range(300)])],
    )


def odd_db():
    return build(
        "odd",
        'create table "order"(id integer primary key, placed text);'
        'create table "order items"(id integer primary key, order_id integer);',
        [('insert into "order" values(?,?)', [(i, f"2024-01-{1 + i % 28:02d}") for i in N]),
         ('insert into "order items" values(?,?)', [(i, 1 + i % 60) for i in range(300)])],
    )


def comp_db():
    pairs = [(s, c) for s in range(1, 41) for c in range(1, 6) if (s + c) % 2]
    marks = pairs + [(41, 1), (42, 2)]  # two marks with no enrolment
    return build(
        "comp",
        "create table enrol(student_id integer, course_id integer, term text, primary key(student_id,course_id));"
        "create table marks(id integer primary key, student_id integer, course_id integer, score integer);",
        [("insert into enrol values(?,?,?)", [(s, c, "T1") for s, c in pairs]),
         ("insert into marks values(?,?,?,?)", [(i, s, c, 50 + i % 40) for i, (s, c) in enumerate(marks)])],
    )


def view_db():
    p = orders("view", VALS)
    mutate(p, "create view v_orders as select * from orders;")
    return p


# (group, name, make_db, change_after_explore, question, gold_sql)
SCENARIOS = [
    ("Finding links", "basic link", lambda: orders("basic", VALS), None, PER_CUSTOMER, gold_per_customer()),
    ("Finding links", "10% orphans", lambda: orders("o10", VALS[:270] + [900 + i % 6 for i in range(30)]), None,
     "How many orders belong to a customer that exists in the customers table?",
     "SELECT COUNT(*) FROM orders o JOIN customers c ON o.customer_id = c.id"),
    ("Finding links", "80% NULLs", lambda: orders("nulls", VALS[:60] + [None] * 240), None, PER_CUSTOMER, gold_per_customer()),
    ("Finding links", "text '007' vs number 7", lambda: orders("zpad", [f"{v:03d}" for v in VALS], "text"), None,
     PER_CUSTOMER, gold_per_customer(cast=True)),
    ("Finding links", "unhelpful column name (buyer)", buyer_db, None, PER_CUSTOMER,
     "SELECT c.name, COUNT(*) FROM orders o JOIN customers c ON o.buyer = c.id GROUP BY c.name"),
    ("Finding links", "upper vs lower case keys", case_db, None,
     "For each country name, how many cities are there? Return the country name and the city count.",
     "SELECT co.name, COUNT(*) FROM cities ci JOIN countries co ON UPPER(ci.country_code) = co.code GROUP BY co.name"),
    ("Finding links", "self reference (manager_id)", self_db, None,
     "For each manager, how many employees report directly to them? Return the manager's name and the count.",
     "SELECT m.name, COUNT(*) FROM employees e JOIN employees m ON e.manager_id = m.id GROUP BY m.name"),
    ("Finding links", "two links to one table", two_db, None,
     "For each user name, how many messages did they send and how many did they receive? Return the user name, sent count and received count.",
     "SELECT u.name, (SELECT COUNT(*) FROM messages m WHERE m.sender_id = u.id), "
     "(SELECT COUNT(*) FROM messages m WHERE m.receiver_id = u.id) FROM users u"),
    ("Finding links", "view present", view_db, None, PER_CUSTOMER, gold_per_customer()),
    ("Finding links", "reserved word and space in names", odd_db, None,
     "For each order date, how many order items are there? Return the date and the item count.",
     'SELECT o.placed, COUNT(*) FROM "order items" i JOIN "order" o ON i.order_id = o.id GROUP BY o.placed'),
    ("Finding links", "two-column key", comp_db, None,
     "How many marks belong to a student and course pair that has an enrolment?",
     "SELECT COUNT(*) FROM marks m JOIN enrol e ON m.student_id = e.student_id AND m.course_id = e.course_id"),
    ("Database changes", "rows edited after exploring", lambda: shop("d_rows"),
     "update orders set customer_id = customer_id + 500 where order_id < 150;",
     "How many orders belong to a customer that exists in the customers table?",
     "SELECT COUNT(*) FROM orders o JOIN customers c ON o.customer_id = c.id"),
    ("Database changes", "column added", lambda: shop("d_add"), "alter table orders add column extra text;",
     PER_CUSTOMER, gold_per_customer()),
    ("Database changes", "new table", lambda: shop("d_new"), "create table logs(id integer primary key);",
     PER_CUSTOMER, gold_per_customer()),
    ("Database changes", "unused column dropped", lambda: shop("d_drop"), "alter table orders drop column note;",
     PER_CUSTOMER, gold_per_customer()),
    ("Database changes", "column renamed", lambda: shop("d_ren"),
     "alter table orders rename column customer_id to cust_id;", PER_CUSTOMER, gold_per_customer("cust_id")),
    ("Database changes", "table renamed", lambda: shop("d_tren"), "alter table customers rename to clients;",
     "For each client name, how many orders did they place? Return the client name and the order count.",
     gold_per_customer(table="clients")),
    ("Database changes", "linked table dropped", lambda: shop("d_tdrop"), "drop table stores;",
     PER_CUSTOMER, gold_per_customer()),
]


def ask(orch, question):
    """One question, waiting out Azure's per-minute token limit (HTTP 429)."""
    for wait in range(6):
        answer = orch.ask(question)
        errs = " ".join(str(a.error) for a in answer.attempts) + str(answer.error)
        if not ("429" in errs or "RateLimit" in errs) or wait == 5:
            return answer
        print(f"   rate limited; waiting 60s (retry {wait + 1}/5)", flush=True)
        time.sleep(60)


out = Path(sys.argv[1])
if len(sys.argv) > 2:  # optional: only these scenario names
    SCENARIOS = [s for s in SCENARIOS if s[1] in sys.argv[2:]]
settings = get_settings()
assert settings.llm.configured, "No LLM configured"
for group, name, make, change, question, gold_sql in SCENARIOS:
    path = make()
    rec = {"group": group, "name": name, "question": question, "gold_sql": gold_sql, "change": change,
           "correct": False, "predicted_sql": None, "attempts": 0, "error": None, "tokens": 0}
    orch = Orchestrator(str(path), settings=settings)
    try:
        orch.connect()
        if change:
            mutate(path, change)
        answer = ask(orch, question)
        rec["predicted_sql"] = answer.sql
        rec["attempts"] = len(answer.attempts)
        rec["error"] = answer.error
        rec["tokens"] = sum(int(a.usage.get("prompt_tokens", 0) or 0) + int(a.usage.get("completion_tokens", 0) or 0)
                            for a in answer.attempts)
        if answer.succeeded:
            gold = orch.db.execute(gold_sql, row_limit=None)
            pred = orch.db.execute(answer.sql or "", row_limit=None)
            if not gold.ok:
                rec["error"] = f"GOLD FAILED: {gold.error}"
            elif pred.ok:
                rec["correct"] = results_match(pred.rows, gold.rows)
                rec["gold_rows"], rec["pred_rows"] = len(gold.rows), len(pred.rows)
                rec["gold_sample"], rec["pred_sample"] = gold.rows[:2], pred.rows[:2]
    except Exception as err:
        rec["error"] = f"{type(err).__name__}: {err}"
    finally:
        orch.close()
    with out.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")
    print(f"{'PASS' if rec['correct'] else 'FAIL'} | {group} | {name} | att={rec['attempts']} tok={rec['tokens']}"
          + ("" if rec["correct"] else f" | {(rec['error'] or '')[:120]}"), flush=True)
print("DONE", flush=True)
