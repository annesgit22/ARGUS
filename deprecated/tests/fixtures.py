"""Test databases.

Two variants of the same data are built:

* ``undocumented`` -- no FOREIGN KEY declarations at all, which is how most
  Spider databases and many real ones look. This is the case the inference
  algorithm exists for.
* ``documented``   -- the same schema with declared foreign keys, to check that
  catalog reading works and that declared keys win over inferred ones.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

CUSTOMERS = [
    (1, "Ada Lovelace", "ada@example.com", "UK", "gold"),
    (2, "Grace Hopper", "grace@example.com", "USA", "gold"),
    (3, "Alan Turing", "alan@example.com", "UK", "silver"),
    (4, "Katherine Johnson", "kj@example.com", "USA", "silver"),
    (5, "Edsger Dijkstra", "ed@example.com", "Netherlands", "bronze"),
    (6, "Barbara Liskov", "bl@example.com", "USA", "gold"),
    (7, "Tim Berners-Lee", "tbl@example.com", "UK", "bronze"),
    (8, "Margaret Hamilton", "mh@example.com", "USA", "gold"),
]

PRODUCTS = [
    (100, "Analytical Engine", "hardware", 12000.0),
    (101, "COBOL Compiler", "software", 800.0),
    (102, "Bombe", "hardware", 9500.0),
    (103, "Orbital Calculator", "software", 450.0),
    (104, "CLU Runtime", "software", 1200.0),
    (105, "Web Server", "software", 300.0),
]

# (order_id, customer_id, order_date, status)
ORDERS = [
    (9001, 1, "2026-08-01", "shipped"),
    (9002, 1, "2026-08-05", "shipped"),
    (9003, 1, "2026-08-12", "pending"),
    (9004, 1, "2026-08-20", "shipped"),
    (9005, 2, "2026-08-02", "shipped"),
    (9006, 2, "2026-08-11", "cancelled"),
    (9007, 3, "2026-07-01", "shipped"),
    (9008, 4, "2026-08-03", "shipped"),
    (9009, 4, "2026-08-09", "shipped"),
    (9010, 4, "2026-08-15", "pending"),
    (9011, 4, "2026-08-21", "shipped"),
    (9012, 5, "2026-06-15", "shipped"),
    (9013, 6, "2026-08-07", "shipped"),
    (9014, 6, "2026-08-18", "shipped"),
    (9015, 8, "2026-08-22", "pending"),
]

# (line_id, order_id, product_id, quantity)
ORDER_ITEMS = [
    (1, 9001, 100, 1), (2, 9001, 101, 2), (3, 9002, 103, 1),
    (4, 9003, 105, 4), (5, 9004, 102, 1), (6, 9005, 101, 1),
    (7, 9006, 104, 3), (8, 9007, 100, 1), (9, 9008, 105, 2),
    (10, 9009, 103, 5), (11, 9010, 104, 1), (12, 9011, 102, 1),
    (13, 9012, 101, 2), (14, 9013, 100, 1), (15, 9014, 105, 3),
    (16, 9015, 103, 2),
]

# (employee_id, full_name, manager_id, region_code)
EMPLOYEES = [
    (1, "Rita Chen", None, "EU"),
    (2, "Sam Okafor", 1, "EU"),
    (3, "Lena Vasquez", 1, "NA"),
    (4, "Noor Haddad", 3, "NA"),
    (5, "Petra Kovacs", 3, "APAC"),
    (6, "Yusuf Demir", 2, "EU"),
]

REGIONS = [
    ("EU", "Europe"),
    ("NA", "North America"),
    ("APAC", "Asia Pacific"),
    ("LATAM", "Latin America"),
]


def _table_sql(documented: bool) -> list[str]:
    fk = documented
    return [
        """
        CREATE TABLE customers (
            customer_id   INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            email         TEXT UNIQUE,
            country       TEXT,
            tier          TEXT
        )
        """,
        """
        CREATE TABLE products (
            product_id   INTEGER PRIMARY KEY,
            product_name TEXT NOT NULL,
            category     TEXT,
            unit_price   REAL
        )
        """,
        f"""
        CREATE TABLE orders (
            order_id    INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            order_date  TEXT,
            status      TEXT
            {", FOREIGN KEY (customer_id) REFERENCES customers (customer_id)" if fk else ""}
        )
        """,
        f"""
        CREATE TABLE order_items (
            line_id    INTEGER PRIMARY KEY,
            order_id   INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity   INTEGER
            {", FOREIGN KEY (order_id) REFERENCES orders (order_id)" if fk else ""}
            {", FOREIGN KEY (product_id) REFERENCES products (product_id)" if fk else ""}
        )
        """,
        """
        CREATE TABLE regions (
            region_code TEXT PRIMARY KEY,
            region_name TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE employees (
            employee_id INTEGER PRIMARY KEY,
            full_name   TEXT NOT NULL,
            manager_id  INTEGER,
            region_code TEXT
            {", FOREIGN KEY (manager_id) REFERENCES employees (employee_id)" if fk else ""}
            {", FOREIGN KEY (region_code) REFERENCES regions (region_code)" if fk else ""}
        )
        """,
    ]


def build_sales_db(path: Path | str, *, documented: bool = False) -> Path:
    """Create the sales test database at ``path`` and return it."""
    path = Path(path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(path))
    try:
        for statement in _table_sql(documented):
            conn.execute(statement)
        conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", CUSTOMERS)
        conn.executemany("INSERT INTO products VALUES (?,?,?,?)", PRODUCTS)
        conn.executemany("INSERT INTO orders VALUES (?,?,?,?)", ORDERS)
        conn.executemany("INSERT INTO order_items VALUES (?,?,?,?)", ORDER_ITEMS)
        conn.executemany("INSERT INTO regions VALUES (?,?)", REGIONS)
        conn.executemany("INSERT INTO employees VALUES (?,?,?,?)", EMPLOYEES)
        conn.commit()
    finally:
        conn.close()
    return path


def apply_drift(path: Path | str) -> None:
    """Mutate the schema so drift detection has something to find."""
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("ALTER TABLE customers ADD COLUMN loyalty_points INTEGER")
        conn.execute("ALTER TABLE products RENAME COLUMN category TO product_category")
        conn.execute("CREATE TABLE shipments (shipment_id INTEGER PRIMARY KEY, order_id INTEGER)")
        conn.execute("DROP TABLE regions")
        conn.commit()
    finally:
        conn.close()


# The relationships an ideal explorer should find in the undocumented variant.
EXPECTED_RELATIONSHIPS = {
    "orders.customer_id->customers.customer_id",
    "order_items.order_id->orders.order_id",
    "order_items.product_id->products.product_id",
    "employees.region_code->regions.region_code",
    "employees.manager_id->employees.employee_id",
}
