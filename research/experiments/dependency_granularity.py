"""How coarse can answer invalidation afford to be?

For every gold SQL in a benchmark dev set, extract the tables and columns it
depends on (sqlglot, with aliases resolved against the real schema). Then, for
every (table, column) pair that at least one query uses, simulate "this
column changed" and count the cached queries each policy would invalidate:

  table-level   : every query that touches the table
  column-level  : only queries that reference the column
  (ground truth): column-level is exact for renames/drops of that column

over-invalidation factor = table-level / column-level, averaged over changes.

Deterministic, no LLM. Usage:
  python -P research/experiments/dependency_granularity.py --root data/spider/spider_data --kind spider
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from collections import defaultdict
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify


def schema_of(db: Path) -> dict[str, dict[str, str]]:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        out = {}
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            out[t.lower()] = {r[1].lower(): (r[2] or "TEXT") for r in conn.execute(f'PRAGMA table_info("{t}")')}
        return out
    finally:
        conn.close()


def deps(sql: str, schema) -> tuple[set[str], set[str]] | None:
    try:
        tree = sqlglot.parse_one(sql, read="sqlite")
        try:
            tree = qualify(tree, schema=schema, dialect="sqlite", validate_qualify_columns=False,
                           identify=False)
        except Exception:  # noqa: BLE001 - fall back to unqualified analysis
            pass
        tables = {t.name.lower() for t in tree.find_all(exp.Table)}
        cols = set()
        for c in tree.find_all(exp.Column):
            name = c.name.lower()
            tbl = (c.table or "").lower()
            if tbl in tables:
                cols.add(f"{tbl}.{name}")
            else:  # unresolved alias: attribute to every table in the query that has the column
                for t in tables:
                    if name in schema.get(t, {}):
                        cols.add(f"{t}.{name}")
        return tables, cols
    except Exception:  # noqa: BLE001
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--kind", choices=["spider", "bird"], default="spider")
    ap.add_argument("--out")
    a = ap.parse_args()
    root = Path(a.root)
    dbdir, key = (root / "database", "query") if a.kind == "spider" else (root / "dev_databases", "SQL")
    examples = json.loads((root / "dev.json").read_text(encoding="utf-8"))
    by_db = defaultdict(list)
    for e in examples:
        by_db[e["db_id"]].append(e[key])

    factors, col_frac, tab_frac, parsed, failed = [], [], [], 0, 0
    for db_id, sqls in sorted(by_db.items()):
        schema = schema_of(dbdir / db_id / f"{db_id}.sqlite")
        dep = []
        for s in sqls:
            d = deps(s, schema)
            if d is None:
                failed += 1
                continue
            parsed += 1
            dep.append(d)
        used_cols = sorted({c for _, cs in dep for c in cs})
        for col in used_cols:
            t = col.split(".")[0]
            n_col = sum(1 for _, cs in dep if col in cs)
            n_tab = sum(1 for ts, _ in dep if t in ts)
            factors.append(n_tab / n_col)
            col_frac.append(n_col / len(dep))
            tab_frac.append(n_tab / len(dep))
    res = {
        "queries_parsed": parsed, "queries_failed_to_parse": failed,
        "column_changes_simulated": len(factors),
        "mean_frac_cache_hit_column_level": round(statistics.mean(col_frac), 4),
        "mean_frac_cache_hit_table_level": round(statistics.mean(tab_frac), 4),
        "mean_over_invalidation_factor": round(statistics.mean(factors), 3),
        "median_over_invalidation_factor": round(statistics.median(factors), 3),
    }
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
