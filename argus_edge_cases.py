"""Edge-case checks for ARGUS on small synthetic SQLite databases.

Run from the ARGUS folder:   python path/to/argus_edge_cases.py
Every database is built in a temporary folder; the project is not modified.
A check states the behaviour we want, so a FAIL can be a known limitation.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.getcwd())
sys.dont_write_bytecode = True
from argus.agents.drift import DriftDetector, apply_schema_changes
from argus.agents.explorer import Explorer
from argus.agents.memory import Memory
from argus.agents.sql_usage import analyse_sql
from argus.config import ExplorationSettings
from argus.db import Database

TMP = Path(tempfile.mkdtemp())
RESULTS = []
N = range(1, 101)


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


def links(path, **kw):
    snap = Explorer(Database(str(path)), ExplorationSettings(**kw)).explore()
    return {r.key.lower() for r in snap.relationships}, snap


def check(group, name, fn):
    try:
        ok, got = fn()
        RESULTS.append((group, name, "PASS" if ok else "FAIL", got))
    except Exception as e:
        RESULTS.append((group, name, "ERROR", f"{type(e).__name__}: {e}"[:150]))


# ---------------------------------------------------------------- finding links
CUST = "create table customers(id integer primary key, name text);"
CUST_ROWS = ("insert into customers values(?,?)", [(i, f"c{i}") for i in N])
LINK = "orders.customer_id->customers.id"
D = "Finding links"
vals = [1 + i % 60 for i in range(300)]


def orders(name, values, coltype="integer", col="customer_id"):
    return build(
        name,
        CUST + f"create table orders(order_id integer primary key, {col} {coltype});",
        [CUST_ROWS, ("insert into orders values(?,?)", list(enumerate(values, 1000)))],
    )


def has(path, link, **kw):
    found, _ = links(path, **kw)
    return link in found, sorted(found)


def none(path, **kw):
    found, _ = links(path, **kw)
    return not found, sorted(found)


check(D, "basic link", lambda: has(orders("basic", vals), LINK))
check(D, "10% of values are orphans: still found",
      lambda: has(orders("o10", vals[:270] + [900 + i % 6 for i in range(30)]), LINK))
check(D, "40% of values are orphans: rejected",
      lambda: none(orders("o40", vals[:180] + [900 + i % 40 for i in range(120)])))
check(D, "80% NULLs in child", lambda: has(orders("nulls", vals[:60] + [None] * 240), LINK))
check(D, "text '007' matches number 7",
      lambda: has(orders("zpad", [f"{v:03d}" for v in vals], "text"), LINK))
def buyer():
    # Sparse customer ids, so the values really do point at customers: unlike
    # a 1..n key, they cannot be matched by accident (compare "quantity").
    ids = [10007 + 7919 * i for i in N]
    p = build(
        "buyer",
        "create table customers(id integer primary key, name text);"
        "create table orders(order_id integer primary key, buyer integer);",
        [("insert into customers values(?,?)", [(c, "x") for c in ids]),
         ("insert into orders values(?,?)", [(i, ids[i % 60]) for i in range(300)])],
    )
    return has(p, "orders.buyer->customers.id")


check(D, "unhelpful column name (buyer)", buyer)
check(D, "yes/no flag is not a link",
      lambda: none(orders("flag", [i % 2 for i in range(300)], col="is_paid")))
check(D, "unrelated small integers (quantity)",
      lambda: none(orders("qty", [1 + i % 20 for i in range(300)], col="quantity")))
check(D, "empty tables: no crash, no links",
      lambda: none(build("empty", CUST + "create table orders(order_id integer primary key, customer_id integer);")))


def case_text():
    p = build(
        "case",
        "create table countries(code text primary key);"
        "create table cities(id integer primary key, country_code text);",
        [("insert into countries values(?)", [(f"AB{i}",) for i in N]),
         ("insert into cities values(?,?)", [(i, f"ab{1 + i % 50}") for i in range(300)])],
    )
    return has(p, "cities.country_code->countries.code")


def self_ref():
    p = build(
        "self",
        "create table employees(id integer primary key, manager_id integer);",
        [("insert into employees values(?,?)", [(i, None if i == 1 else 1 + i // 5) for i in N])],
    )
    return has(p, "employees.manager_id->employees.id")


def two_refs():
    p = build(
        "two",
        "create table users(id integer primary key, name text);"
        "create table messages(id integer primary key, sender_id integer, receiver_id integer);",
        [("insert into users values(?,?)", [(i, f"u{i}") for i in N]),
         ("insert into messages values(?,?,?)",
          [(i, 1 + i % 70, 1 + (i * 7) % 80) for i in range(300)])],
    )
    found, _ = links(p)
    want = {"messages.sender_id->users.id", "messages.receiver_id->users.id"}
    return want <= found, sorted(found)


def view():
    p = orders("view", vals)
    mutate(p, "create view v_orders as select * from orders;")
    found, _ = links(p)
    return LINK in found and not any("v_orders" in f for f in found), sorted(found)


def odd_names():
    p = build(
        "odd",
        'create table "order"(id integer primary key);'
        'create table "order items"(id integer primary key, order_id integer);',
        [('insert into "order" values(?)', [(i,) for i in N]),
         ('insert into "order items" values(?,?)', [(i, 1 + i % 60) for i in range(300)])],
    )
    return has(p, "order items.order_id->order.id")


def non_unique():
    p = build(
        "dup",
        "create table customers(id integer, name text);"
        "create table orders(order_id integer primary key, customer_id integer);",
        [("insert into customers values(?,?)", [(1 + i % 50, "x") for i in range(100)]),
         ("insert into orders values(?,?)", [(i, 1 + i % 50) for i in range(300)])],
    )
    return none(p)


def late_dup():
    p = build(
        "late",
        "create table parts(part_no integer, label text);"
        "create table uses(id integer primary key, part_no integer);",
        [("insert into parts values(?,?)",
          [(i, "x") for i in range(1, 1001)] + [(i, "y") for i in range(1, 200)]),
         ("insert into uses values(?,?)", [(i, 1 + i % 80) for i in range(300)])],
    )
    found, _ = links(p, full_scan_row_limit=100)
    return "uses.part_no->parts.part_no" not in found, sorted(found)


def composite(on):
    pairs = [(s, c) for s in range(1, 41) for c in range(1, 6) if (s + c) % 2]
    p = build(
        f"comp{on}",
        "create table enrol(student_id integer, course_id integer, primary key(student_id,course_id));"
        "create table marks(id integer primary key, student_id integer, course_id integer, score integer);",
        [("insert into enrol values(?,?)", pairs),
         ("insert into marks values(?,?,?,?)", [(i, s, c, 50) for i, (s, c) in enumerate(pairs)])],
    )
    found, _ = links(p, composite_fks=on)
    want = {"marks.student_id->enrol.student_id", "marks.course_id->enrol.course_id"}
    return found == want, sorted(found)


def repeatable():
    p = orders("rep", vals)
    a, b = links(p)[0], links(p)[0]
    return a == b, f"{len(a)} vs {len(b)}"


check(D, "upper vs lower case keys", case_text)
check(D, "self reference (manager_id)", self_ref)
check(D, "two links to one table", two_refs)
check(D, "view adds no fake links", view)
check(D, "reserved word and space in names", odd_names)
check(D, "target column has repeats: rejected", non_unique)
check(D, "repeats only appear late in a big table", late_dup)
check(D, "two-column key only (default settings)", lambda: composite(False))
check(D, "two-column key only (feature on)", lambda: composite(True))
check(D, "same result on two runs", repeatable)


# ------------------------------------------------------------- database changes
def shop(name):
    return build(
        name,
        CUST
        + "create table stores(id integer primary key, city text);"
        "create table orders(order_id integer primary key, customer_id integer, store_id integer, note text);",
        [CUST_ROWS,
         ("insert into stores values(?,?)", [(i, "k") for i in range(1, 41)]),
         ("insert into orders values(?,?,?,?)",
          [(i, 1 + i % 60, 1 + i % 30, "n") for i in range(300)])],
    )


def drift(name, change, refresh=False):
    p = shop(name)
    db = Database(str(p))
    mem = Memory(TMP / f"{name}.mem")
    _, snap = links(p)
    mem.save_snapshot(snap, url=db.url)
    mem.record_snapshot_hypotheses(snap)
    mutate(p, change)
    if refresh:
        # Detect the change, then re-explore what moved, as ARGUS does.
        report, _ = apply_schema_changes(db, mem, snap)
    else:
        report = DriftDetector(db, mem).check()
    hyps = {h.subject.lower(): h.status.value for h in mem.hypotheses(db.database_id)}
    return report, hyps


def stale(h):
    return sorted(k for k, v in h.items() if v == "stale")


S = "orders.store_id->stores.id"
G = "Database changes"


def expect(name, change, test, refresh=False):
    def run():
        r, h = drift("d" + str(len(RESULTS)), change, refresh)
        return test(r, h), f"changed={r.changed} stale={stale(h)}"

    check(G, name, run)


expect("nothing changed", "select 1;", lambda r, h: not r.changed)
expect("rows edited only: noticed",
       "update orders set customer_id = customer_id + 500;", lambda r, h: r.changed)
expect("column added: nothing forgotten",
       "alter table orders add column extra text;", lambda r, h: r.changed and not stale(h))
expect("new table: nothing forgotten",
       "create table logs(id integer primary key);", lambda r, h: r.changed and not stale(h))
expect("unused column dropped: links kept",
       "alter table orders drop column note;",
       lambda r, h: h.get(LINK) != "stale" and h.get(S) != "stale")
expect("linked column dropped: only its link",
       "alter table orders drop column customer_id;",
       lambda r, h: h.get(LINK) == "stale" and h.get(S) != "stale")
expect("column renamed: other link kept",
       "alter table orders rename column customer_id to cust_id;",
       lambda r, h: h.get(S) != "stale")
expect("table renamed: link carried over",
       "alter table customers rename to clients;",
       lambda r, h: h.get("orders.customer_id->clients.id") not in (None, "stale"),
       refresh=True)
expect("table dropped: other link kept",
       "drop table stores;", lambda r, h: h.get(S) == "stale" and h.get(LINK) != "stale")
expect("dropped and recreated identically",
       "create table t as select * from stores; drop table stores;"
       "create table stores(id integer primary key, city text);"
       "insert into stores select * from t; drop table t;",
       lambda r, h: not r.changed)

# ------------------------------------------------------------------ reading SQL
SCHEMA = {"customers": {"id", "name"}, "orders": {"order_id", "customer_id", "store_id"}}
PAIR = frozenset({("orders", "customer_id"), ("customers", "id")})
U = "Reading SQL"


def reads(sql, joined):
    pairs = analyse_sql(sql, "sqlite", SCHEMA).join_pairs
    return (PAIR in pairs) == joined, str([sorted(p) for p in pairs])


for name, sql, joined in [
    ("JOIN ... ON", "select * from orders o join customers c on o.customer_id = c.id", True),
    ("join written in WHERE", "select * from orders, customers where orders.customer_id = customers.id", True),
    ("IN subquery", "select * from orders where customer_id in (select id from customers)", True),
    ("EXISTS subquery", "select * from customers c where exists (select 1 from orders o where o.customer_id = c.id)", True),
    ("join through a WITH block", "with x as (select customer_id from orders) select * from x join customers c on x.customer_id = c.id", True),
    ("both tables, no join", "select * from orders, customers", False),
]:
    check(U, name, lambda s=sql, j=joined: reads(s, j))

for group, name, status, got in RESULTS:
    print(f"{status:5} | {group} | {name}" + (f" | {got}" if status != "PASS" else ""))
print({k: sum(r[2] == k for r in RESULTS) for k in ("PASS", "FAIL", "ERROR")})
