"""Blind relationship-discovery accuracy suite over the local databases.

Runs the explorer with declared foreign keys hidden against every database
in ``D:\\databases`` (SQLite) and the PostgreSQL copies, scores the inferred
relationships against ground truth, and writes one JSON report.

Ground truth:
  * SQLite files that declare foreign keys (BIRD dev, chinook, sakila):
    the declared keys themselves.
  * ``no_keys`` copies: the declared keys of the keyed original, restricted
    to the tables that exist in the copy.
  * olist (SQLite and PostgreSQL): ``olist_ground_truth.json``.
  * PostgreSQL ``bird_*``: the declared keys of the matching BIRD SQLite file.

Usage::

    python bench/accuracy_suite.py --code-root <dir containing argus/> \
        --out report.json [--only name ...] [--snapshots DIR]

``--code-root`` lets the same suite score the original and the modified
code, so every comparison is like for like.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

DATA = Path(r"D:\databases")
PG = "postgresql://postgres:postgres@localhost:5432/{db}"
BIRD = DATA / "bird" / "dev_databases"


def sqlite_truth(path: Path) -> set[str]:
    import sqlite3

    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        pks = {}
        for t in tables:
            pk = [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")') if r[5]]
            pks[t.lower()] = pk
        truth: set[str] = set()
        by_lower = {t.lower(): t for t in tables}
        for t in tables:
            groups: dict[int, list] = {}
            for row in conn.execute(f'PRAGMA foreign_key_list("{t}")'):
                groups.setdefault(row[0], []).append(row)
            for rows in groups.values():
                rows.sort(key=lambda r: r[1])
                parent = rows[0][2]
                parent_cols = [r[4] for r in rows]
                if any(c is None for c in parent_cols):
                    # "REFERENCES t" with no column list means its primary key.
                    parent_cols = pks.get(parent.lower(), [])
                child_cols = [r[3] for r in rows]
                if len(parent_cols) != len(child_cols):
                    continue
                parent = by_lower.get(parent.lower(), parent)
                for c, p in zip(child_cols, parent_cols):
                    truth.add(f"{t}.{c}->{parent}.{p}".lower())
        return truth
    finally:
        conn.close()


def pg_truth(url: str) -> set[str]:
    from sqlalchemy import create_engine, inspect

    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        truth = set()
        for table in inspector.get_table_names():
            for fk in inspector.get_foreign_keys(table):
                for c, p in zip(fk["constrained_columns"], fk["referred_columns"]):
                    truth.add(f"{table}.{c}->{fk['referred_table']}.{p}".lower())
        return truth
    finally:
        engine.dispose()


def olist_truth() -> set[str]:
    data = json.loads((DATA / "olist_ground_truth.json").read_text())
    truth = set()
    for fk in data["foreign_keys"]:
        for c, p in zip(fk["columns"], fk["ref_columns"]):
            truth.add(f"{fk['table']}.{c}->{fk['ref_table']}.{p}".lower())
    return truth


def restrict(truth: set[str], tables: set[str]) -> set[str]:
    out = set()
    for key in truth:
        child, _, parent = key.partition("->")
        if child.split(".")[0] in tables and parent.split(".")[0] in tables:
            out.add(key)
    return out


def targets() -> list[dict]:
    out = []
    for folder in sorted(BIRD.iterdir()):
        db = folder / f"{folder.name}.sqlite"
        if db.exists():
            out.append({"name": f"sqlite:{folder.name}", "target": str(db), "truth": ("sqlite", db)})
    out.append({"name": "sqlite:chinook", "target": str(DATA / "chinook.db"),
                "truth": ("sqlite", DATA / "chinook.db")})
    out.append({"name": "sqlite:sakila", "target": str(DATA / "sqlite-sakila.db"),
                "truth": ("sqlite", DATA / "sqlite-sakila.db")})
    out.append({"name": "sqlite:no_keys_chinook", "target": str(DATA / "no_keys" / "chinook.db"),
                "truth": ("sqlite_restrict", DATA / "chinook.db")})
    out.append({"name": "sqlite:no_keys_sakila", "target": str(DATA / "no_keys" / "sqlite-sakila.db"),
                "truth": ("sqlite_restrict", DATA / "sqlite-sakila.db")})
    out.append({"name": "sqlite:olist", "target": str(DATA / "olist.db"), "truth": ("olist", None)})
    out.append({"name": "pg:olist", "target": PG.format(db="olist"), "truth": ("olist", None)})
    for folder in sorted(BIRD.iterdir()):
        db = folder / f"{folder.name}.sqlite"
        if db.exists():
            out.append({"name": f"pg:bird_{folder.name}", "target": PG.format(db=f"bird_{folder.name}"),
                        "truth": ("sqlite", db)})
    dl = DATA / "downloaded"
    if (dl / "northwind" / "northwind.db").exists():
        out.append({"name": "sqlite:dl_northwind", "target": str(dl / "northwind" / "northwind.db"),
                    "truth": ("sqlite", dl / "northwind" / "northwind.db")})
    out.append({"name": "pg:dl_pagila", "target": PG.format(db="pagila_dl"),
                "truth": ("pg_declared", PG.format(db="pagila_dl"))})
    out.append({"name": "pg:musicbrainz",
                "target": PG.format(db="musicbrainz") + "?options=-csearch_path%3Dmusicbrainz",
                "truth": ("none", None)})
    return out


def undirected(key: str) -> frozenset[str]:
    child, _, parent = key.partition("->")
    return frozenset({child, parent})


def dump_snapshot(snapshot) -> dict:
    data = snapshot.to_dict()
    data.pop("explored_at", None)
    data.pop("duration_seconds", None)
    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--skip", nargs="*", default=[])
    parser.add_argument("--snapshots")
    parser.add_argument("--env", nargs="*", default=[], help="KEY=VALUE settings overrides")
    parser.add_argument("--timeout", type=float, default=600.0,
                        help="per-query timeout in seconds (the app default is 30)")
    args = parser.parse_args()

    import os

    for item in args.env:
        k, _, v = item.partition("=")
        os.environ[k] = v
    sys.path.insert(0, str(Path(args.code_root).resolve()))
    from argus.agents.explorer import Explorer
    from argus.config import ExplorationSettings
    from argus.db import Database

    import argus

    print("argus imported from", Path(argus.__file__).parent, file=sys.stderr)
    settings = ExplorationSettings()
    report = {"code_root": str(Path(args.code_root).resolve()), "env": args.env, "databases": []}
    total = {"tp": 0, "fp": 0, "fn": 0}

    for spec in targets():
        if args.only and not any(o in spec["name"] for o in args.only):
            continue
        if any(s in spec["name"] for s in args.skip):
            continue
        kind, source = spec["truth"]
        entry = {"name": spec["name"]}
        started = time.monotonic()
        db = None
        try:
            db = Database(spec["target"], query_timeout=args.timeout)
            snapshot = Explorer(db, settings, use_declared=False).explore()
            names = {t.name.lower() for t in snapshot.tables}
            if kind == "sqlite":
                truth = restrict(sqlite_truth(source), names)
            elif kind == "sqlite_restrict":
                truth = restrict(sqlite_truth(source), names)
            elif kind == "pg_declared":
                truth = restrict(pg_truth(source), names)
            elif kind == "olist":
                truth = restrict(olist_truth(), names)
            else:
                truth = set()  # no ground truth: relationships recorded only
            found = {r.key.lower() for r in snapshot.relationships if not r.declared}
            fset = {undirected(k) for k in found}
            tset = {undirected(k) for k in truth}
            hits = fset & tset
            entry.update(
                tables=len(snapshot.tables),
                truth=len(tset),
                found=len(fset),
                tp=len(hits),
                fp=len(fset - tset),
                fn=len(tset - fset),
                missed=sorted(" <-> ".join(sorted(k)) for k in tset - fset),
                spurious=sorted(" <-> ".join(sorted(k)) for k in fset - tset),
                relationships=[
                    {
                        "key": r.key,
                        "confidence": r.confidence,
                        "inclusion": r.inclusion,
                        "sampled": r.sampled,
                        "notes": r.notes,
                    }
                    for r in snapshot.relationships
                ],
            )
            total["tp"] += entry["tp"]
            total["fp"] += entry["fp"]
            total["fn"] += entry["fn"]
            if args.snapshots:
                out_dir = Path(args.snapshots)
                out_dir.mkdir(parents=True, exist_ok=True)
                safe = spec["name"].replace(":", "_")
                (out_dir / f"{safe}.json").write_text(
                    json.dumps(dump_snapshot(snapshot), indent=1, sort_keys=True)
                )
        except Exception as err:  # keep going; record the failure
            entry["error"] = f"{type(err).__name__}: {err}"
        finally:
            if db is not None:
                db.dispose()
        entry["seconds"] = round(time.monotonic() - started, 2)
        report["databases"].append(entry)
        print(
            f"{spec['name']:40s} tp={entry.get('tp')} fp={entry.get('fp')} "
            f"fn={entry.get('fn')} {entry['seconds']}s {entry.get('error', '')}",
            file=sys.stderr,
            flush=True,
        )

    tp, fp, fn = total["tp"], total["fp"], total["fn"]
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    report["micro"] = {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(p, 4), "recall": round(r, 4),
        "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=1))
    print(json.dumps(report["micro"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
