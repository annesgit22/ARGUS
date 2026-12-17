"""Failure-driven experiment: does ARGUS's stored knowledge go stale, and does it notice?

Deterministic. No LLM is used. For each SQLite database and each mutation:

1. Copy the DB, explore it (blind mode by default: declared FKs are ignored), and
   write the snapshot and hypotheses into a fresh Memory, exactly as ARGUS does.
2. Execute every gold SQL for that DB (Spider/BIRD dev) and keep the results. This
   stands in for a cache of "verified" question->SQL pairs.
3. Apply one mutation to the copy (DDL or data-only).
4. Run ARGUS's DriftDetector against memory (this is what `drift_check` does) and record
   what it flags and marks stale.
5. Ground truth: re-explore the mutated DB from scratch into a separate Memory and
   compare hypothesis by hypothesis.
       truly_invalid = an old hypothesis that is missing from, or materially different in,
                       the fresh exploration
       flagged       = marked STALE by the detector
       missed        = truly_invalid and not flagged   (silent staleness)
       over          = flagged and not truly_invalid   (needless invalidation)
6. Re-execute the gold SQL: error / same result / different result.

Mutations (each applied separately to a pristine copy):
  -    noop                 - control: nothing changes (checks the ground-truth comparison is stable)
  DDL  rename_fk_child_col  - ALTER TABLE .. RENAME COLUMN on the child side of an inferred FK
  DDL  rename_parent_table  - ALTER TABLE .. RENAME TO on the parent side of an inferred FK
  DDL  drop_nonkey_col      - drop one non-key column from a table that participates in an FK
  DDL  add_col              - add a nullable column (purely additive)
  DATA recode_category      - re-code every value of a low-cardinality text column
                              ('Europe' -> 'EUROPE_V2'): meaning unchanged, encoding changed
  DATA rescale_numeric      - multiply a non-key numeric column by 100 (e.g. units -> cents)
  DATA orphan_children      - point 30% of a child FK column's rows at a value absent from the parent
  DATA new_category_value   - set 30% of a low-cardinality text column to a brand-new value

Usage:
  python -P research/experiments/drift_staleness.py --root data/spider/spider_data \
      --kind spider --limit-dbs 20 --out research/experiments/results/spider.json
  python -P research/experiments/drift_staleness.py --db path/to/x.sqlite --out ...
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import sqlite3
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from argus.agents.drift import DriftDetector, apply_schema_changes  # noqa: E402
from argus.agents.explorer import Explorer  # noqa: E402
from argus.agents.memory import Memory  # noqa: E402
from argus.config import get_settings  # noqa: E402
from argus.db import Database  # noqa: E402
from argus.models import HypothesisKind, HypothesisStatus  # noqa: E402

MUTATIONS = [
    "noop",
    "rename_fk_child_col",
    "rename_parent_table",
    "drop_nonkey_col",
    "add_col",
    "recode_category",
    "rescale_numeric",
    "orphan_children",
    "new_category_value",
]
DDL = {"rename_fk_child_col", "rename_parent_table", "drop_nonkey_col", "add_col"}


# ----------------------------------------------------------------- helpers


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def explore_into(db_path: Path, memory: Memory, blind: bool):
    database = Database(str(db_path))
    try:
        t0 = time.perf_counter()
        snap = Explorer(database, get_settings().exploration, use_declared=not blind).explore()
        elapsed = time.perf_counter() - t0
        memory.save_snapshot(snap, url=database.url)
        memory.record_snapshot_hypotheses(snap)
        return snap, elapsed, database.database_id
    finally:
        database.dispose()


def hyp_signature(h) -> tuple:
    """What has to stay equal for a stored hypothesis to still be true."""
    s = h.statement
    if h.kind == HypothesisKind.FOREIGN_KEY:
        return ("fk",)
    if h.kind == HypothesisKind.PRIMARY_KEY:
        return ("pk", tuple(sorted(c.lower() for c in s.get("columns", []))))
    if h.kind == HypothesisKind.VALUE_DOMAIN:
        return ("vd", int(s.get("distinct_count") or 0),
                tuple(sorted(str(v) for v in s.get("examples", []))))
    return (h.kind.value,)


def run_gold(db_path: Path, sqls: list[str], timeout_rows: int = 5000):
    """Execute gold SQL with a plain read-only sqlite3 connection."""
    out = []
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.text_factory = lambda b: b.decode("utf-8", "replace")
    deadline = [0.0]

    def handler():
        return 1 if time.perf_counter() > deadline[0] else 0

    conn.set_progress_handler(handler, 10000)
    try:
        for sql in sqls:
            deadline[0] = time.perf_counter() + 10.0
            try:
                rows = conn.execute(sql).fetchmany(timeout_rows)
                out.append(("ok", Counter(tuple(map(repr, r)) for r in rows)))
            except Exception as err:  # noqa: BLE001
                out.append(("error", type(err).__name__ + ": " + str(err)[:120]))
    finally:
        conn.close()
    return out


def columns_of(conn, table):
    return conn.execute(f"PRAGMA table_info({q(table)})").fetchall()


# --------------------------------------------------------------- mutations


def pick_targets(snap, gold_sqls, rng):
    """Pick concrete tables/columns for each mutation from what ARGUS inferred."""
    gold_text = " ".join(gold_sqls).lower()
    inferred = [r for r in snap.relationships if not r.declared]
    t = {}
    if inferred:
        # Prefer an FK that gold SQL actually uses, so the cache check has something to show.
        used = [r for r in inferred if r.child_column.lower() in gold_text] or inferred
        r = rng.choice(used)
        t["fk"] = r
    tables = {tb.name: tb for tb in snap.tables}
    fk_tables = {r.child_table for r in inferred} | {r.parent_table for r in inferred}
    key_cols = {(r.child_table, r.child_column) for r in inferred} | {
        (r.parent_table, r.parent_column) for r in inferred}
    nonkey = [(tb.name, c.name) for name in sorted(fk_tables) if (tb := tables.get(name))
              for c in tb.columns
              if not c.is_primary_key and (tb.name, c.name) not in key_cols]
    if nonkey:
        t["nonkey"] = rng.choice(nonkey)
    cats = [(tb.name, c.name) for tb in snap.tables for c in tb.columns
            if c.distinct_count and 2 <= c.distinct_count <= 25 and c.example_values
            and not c.is_primary_key and (tb.name, c.name) not in key_cols
            and all(isinstance(v, str) for v in c.example_values)]
    cats_used = [x for x in cats if x[1].lower() in gold_text] or cats
    if cats_used:
        t["cat"] = rng.choice(cats_used)
    nums = [(tb.name, c.name) for tb in snap.tables for c in tb.columns
            if any(k in (c.data_type or "").upper() for k in ("INT", "REAL", "NUM", "FLOAT", "DOUB", "DEC"))
            and not c.is_primary_key and (tb.name, c.name) not in key_cols
            and not c.name.lower().endswith("id") and c.distinct_count and c.distinct_count > 2]
    nums_used = [x for x in nums if x[1].lower() in gold_text] or nums
    if nums_used:
        t["num"] = rng.choice(nums_used)
    return t


def apply_mutation(db_path: Path, kind: str, t: dict) -> str | None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("PRAGMA legacy_alter_table=OFF")
    try:
        if kind == "noop":
            desc = "no change (control)"
        elif kind == "rename_fk_child_col":
            if "fk" not in t:
                return None
            r = t["fk"]
            conn.execute(f"ALTER TABLE {q(r.child_table)} RENAME COLUMN {q(r.child_column)} "
                         f"TO {q(r.child_column + '_v2')}")
            desc = f"{r.child_table}.{r.child_column} -> {r.child_column}_v2"
        elif kind == "rename_parent_table":
            if "fk" not in t or t["fk"].parent_table == t["fk"].child_table:
                return None
            r = t["fk"]
            conn.execute(f"ALTER TABLE {q(r.parent_table)} RENAME TO {q(r.parent_table + '_v2')}")
            desc = f"{r.parent_table} -> {r.parent_table}_v2"
        elif kind == "drop_nonkey_col":
            if "nonkey" not in t:
                return None
            tb, col = t["nonkey"]
            conn.execute(f"ALTER TABLE {q(tb)} DROP COLUMN {q(col)}")
            desc = f"drop {tb}.{col}"
        elif kind == "add_col":
            tb = (t["fk"].child_table if "fk" in t else
                  conn.execute("SELECT name FROM sqlite_master WHERE type='table' "
                               "AND name NOT LIKE 'sqlite_%' LIMIT 1").fetchone()[0])
            conn.execute(f"ALTER TABLE {q(tb)} ADD COLUMN argus_new_col TEXT")
            desc = f"add {tb}.argus_new_col"
        elif kind == "recode_category":
            if "cat" not in t:
                return None
            tb, col = t["cat"]
            conn.execute(f"UPDATE {q(tb)} SET {q(col)} = UPPER({q(col)}) || '_V2' "
                         f"WHERE {q(col)} IS NOT NULL")
            desc = f"recode {tb}.{col} (x -> UPPER(x)||'_V2')"
        elif kind == "rescale_numeric":
            if "num" not in t:
                return None
            tb, col = t["num"]
            conn.execute(f"UPDATE {q(tb)} SET {q(col)} = {q(col)} * 100 "
                         f"WHERE typeof({q(col)}) IN ('integer','real')")
            desc = f"rescale {tb}.{col} x100"
        elif kind == "orphan_children":
            if "fk" not in t:
                return None
            r = t["fk"]
            conn.execute(
                f"UPDATE {q(r.child_table)} SET {q(r.child_column)} = -987654 "
                f"WHERE rowid IN (SELECT rowid FROM {q(r.child_table)} "
                f"WHERE abs(random()) % 10 < 3)")
            desc = f"orphan 30% of {r.child_table}.{r.child_column}"
        elif kind == "new_category_value":
            if "cat" not in t:
                return None
            tb, col = t["cat"]
            conn.execute(
                f"UPDATE {q(tb)} SET {q(col)} = 'ARGUS_NEW_VALUE' WHERE rowid IN "
                f"(SELECT rowid FROM {q(tb)} WHERE abs(random()) % 10 < 3)")
            desc = f"30% of {tb}.{col} -> 'ARGUS_NEW_VALUE'"
        else:
            raise ValueError(kind)
        conn.commit()
        return desc
    except sqlite3.Error as err:
        return f"FAILED: {err}"
    finally:
        conn.close()


# -------------------------------------------------------------- experiment


def one(db_src: Path, gold_sqls: list[str], kind: str, seed: int, blind: bool, work: Path):
    rng = random.Random(seed)
    wdir = work / f"{db_src.stem}_{kind}"
    if wdir.exists():
        shutil.rmtree(wdir)
    (wdir / "a").mkdir(parents=True)
    (wdir / "b").mkdir(parents=True)
    db = wdir / "a" / db_src.name
    shutil.copy2(db_src, db)

    mem = Memory(wdir / "mem_a.sqlite")
    snap, t_explore, dbid = explore_into(db, mem, blind)
    before_hyps = {(h.kind.value, h.subject): h for h in mem.hypotheses(dbid)}
    gold_before = run_gold(db, gold_sqls)

    targets = pick_targets(snap, gold_sqls, rng)
    desc = apply_mutation(db, kind, targets)
    if desc is None or desc.startswith("FAILED"):
        mem.close()
        return {"db": db_src.stem, "mutation": kind, "applied": False, "detail": desc}

    # What ARGUS's drift_check sees.
    database = Database(str(db))
    t0 = time.perf_counter()
    report = DriftDetector(database, mem).check()
    t_check = time.perf_counter() - t0
    after_hyps = {(h.kind.value, h.subject): h for h in mem.hypotheses(dbid)}
    flagged = {k for k, h in after_hyps.items() if h.status == HypothesisStatus.STALE}

    # Incremental refresh cost (what the PostgreSQL listener path does).
    t_incr = None
    if report.changed:
        mem2 = Memory(wdir / "mem_incr.sqlite")
        mem2.save_snapshot(snap, url=database.url)
        mem2.record_snapshot_hypotheses(snap)
        t0 = time.perf_counter()
        apply_schema_changes(database, mem2, snap, None, invalidate=True)
        t_incr = time.perf_counter() - t0
        mem2.close()
    database.dispose()

    # Ground truth: fresh exploration of the mutated DB.
    db_b = wdir / "b" / db_src.name
    shutil.copy2(db, db_b)
    mem_b = Memory(wdir / "mem_b.sqlite")
    _, t_full, _ = explore_into(db_b, mem_b, blind)
    fresh = {(h.kind.value, h.subject): h for h in mem_b.hypotheses(dbid)}
    mem_b.close()

    truly_invalid = {k for k, h in before_hyps.items()
                     if k not in fresh or hyp_signature(fresh[k]) != hyp_signature(h)}
    missed = truly_invalid - flagged
    over = flagged - truly_invalid
    by_kind = defaultdict(lambda: Counter())
    for k in before_hyps:
        c = by_kind[k[0]]
        c["total"] += 1
        c["invalid"] += k in truly_invalid
        c["flagged"] += k in flagged
        c["missed"] += k in missed
        c["over"] += k in over

    gold_after = run_gold(db, gold_sqls)
    g = Counter()
    for (sa, ra), (sb, rb) in zip(gold_before, gold_after):
        if sa != "ok":
            g["error_before"] += 1
        elif sb != "ok":
            g["error_after"] += 1        # loud: the cached SQL now fails
        elif ra == rb:
            g["same_result"] += 1
        else:
            g["changed_result"] += 1     # silent: the cached SQL runs but answers differently
    mem.close()
    return {
        "db": db_src.stem, "mutation": kind, "class": "DDL" if kind in DDL else "DATA",
        "applied": True, "detail": desc,
        "drift_detected": report.changed, "drift_summary": report.summary,
        "hypotheses_total": len(before_hyps), "truly_invalid": len(truly_invalid),
        "flagged_stale": len(flagged), "missed": len(missed), "over_invalidated": len(over),
        "by_kind": {k: dict(v) for k, v in by_kind.items()},
        "missed_examples": sorted("|".join(k) for k in missed)[:5],
        "gold": dict(g), "gold_total": len(gold_sqls),
        "t_drift_check_s": round(t_check, 4), "t_incremental_s": None if t_incr is None else round(t_incr, 4),
        "t_full_explore_s": round(t_full, 4), "t_initial_explore_s": round(t_explore, 4),
        "tables": len(snap.tables), "inferred_fks": sum(1 for r in snap.relationships if not r.declared),
    }


def load_gold(root: Path, kind: str) -> tuple[dict[str, Path], dict[str, list[str]]]:
    if kind == "spider":
        dbdir, qfile, key = root / "database", root / "dev.json", "query"
    else:
        dbdir, qfile, key = root / "dev_databases", root / "dev.json", "SQL"
    dbs = {p.parent.name: p for p in dbdir.glob("*/*.sqlite")}
    gold = defaultdict(list)
    if qfile.exists():
        for ex in json.loads(qfile.read_text(encoding="utf-8")):
            gold[ex["db_id"]].append(ex[key])
    return dbs, gold


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", action="append", default=[])
    ap.add_argument("--root")
    ap.add_argument("--kind", choices=["spider", "bird"], default="spider")
    ap.add_argument("--limit-dbs", type=int, default=0)
    ap.add_argument("--only-with-gold", action="store_true")
    ap.add_argument("--declared", action="store_true", help="read declared FKs instead of blind mode")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    dbs: dict[str, Path] = {Path(p).stem: Path(p) for p in args.db}
    gold: dict[str, list[str]] = defaultdict(list)
    if args.root:
        d, g = load_gold(Path(args.root), args.kind)
        dbs.update(d)
        gold.update(g)
    names = sorted(dbs)
    if args.only_with_gold:
        names = [n for n in names if gold.get(n)]
    if args.limit_dbs:
        names = names[: args.limit_dbs]

    work = Path(tempfile.mkdtemp(prefix="argus_drift_"))
    results = []
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(names):
        for kind in MUTATIONS:
            try:
                r = one(dbs[name], gold.get(name, []), kind, args.seed + i, not args.declared, work)
            except Exception as err:  # noqa: BLE001
                r = {"db": name, "mutation": kind, "applied": False, "detail": f"ERROR {type(err).__name__}: {err}"}
            finally:
                # Each case copies the DB twice; BIRD DBs are large, so free the space at once.
                shutil.rmtree(work / f"{dbs[name].stem}_{kind}", ignore_errors=True)
            results.append(r)
            print(json.dumps({k: r.get(k) for k in ("db", "mutation", "applied", "drift_detected",
                                                     "truly_invalid", "flagged_stale", "missed",
                                                     "over_invalidated", "gold")}), flush=True)
        out.write_text(json.dumps({"args": vars(args), "results": results}, indent=1), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
