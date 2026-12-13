"""Schema-RAG retrieval accuracy over the BIRD dev questions (no LLM needed).

For every BIRD dev question, the tables its gold SQL reads are the ground
truth; the retriever is scored on whether it selects them. This isolates
retrieval -- including the vector rescue layer -- from SQL generation.

Usage::

    python bench/retrieval_suite.py --code-root <dir containing argus/> \
        --out report.json [--variant default|none|salted] [--no-evidence] [--hops N]

Like ``argus bench``, the question's BIRD evidence is passed to retrieval as
the hint unless ``--no-evidence`` is given.

``--variant`` swaps the embedding used by the vector layer:
  * ``default`` -- whatever the code under ``--code-root`` does;
  * ``none``    -- vector rescue disabled (BM25 + graph only);
  * ``salted``  -- Python's per-process ``hash()``, the original behaviour.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BIRD = Path(r"D:\databases\bird")


def gold_tables(sql: str) -> set[str]:
    import sqlglot
    from sqlglot import expressions as exp

    try:
        tree = sqlglot.parse_one(sql, read="sqlite")
    except Exception:
        return set()
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    return {
        t.name.lower()
        for t in tree.find_all(exp.Table)
        if t.name and t.name.lower() not in ctes
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--variant", default="default", choices=["default", "none", "salted"])
    parser.add_argument("--max-tables", type=int, default=8)
    parser.add_argument("--no-evidence", action="store_true",
                        help="Retrieve from the question alone, ignoring BIRD's evidence.")
    parser.add_argument("--hops", type=int, default=None,
                        help="Graph expansion hops (default: the retriever's default).")
    args = parser.parse_args()

    sys.path.insert(0, str(Path(args.code_root).resolve()))
    import numpy as np

    from argus.agents import vector_index
    from argus.agents.explorer import Explorer
    from argus.agents.retriever import SchemaRetriever
    from argus.config import ExplorationSettings
    from argus.db import Database

    if args.variant == "salted":
        def salted(tokens):
            vec = np.zeros(vector_index._DIM, dtype="float32")
            for token in tokens:
                digest = hash(token)
                vec[digest % vector_index._DIM] += 1.0 if (digest // vector_index._DIM) % 2 == 0 else -1.0
            norm = float(np.linalg.norm(vec))
            return vec / norm if norm > 0 else vec

        vector_index._hash_embed = salted
    elif args.variant == "none":
        vector_index.VectorIndex.similarity = lambda self, tokens: {}

    import inspect

    params = inspect.signature(SchemaRetriever.retrieve).parameters
    extra: dict = {}
    if args.hops is not None:
        extra["expansion_hops"] = args.hops

    def retrieve(retriever, q):
        kwargs = dict(extra, max_tables=args.max_tables)
        # Older code (e.g. deprecated/) has no hint parameter.
        if "hint" in params and not args.no_evidence:
            kwargs["hint"] = q.get("evidence", "")
        return retriever.retrieve(q["question"], **kwargs)

    questions = json.loads((BIRD / "dev_20240627" / "dev.json").read_text(encoding="utf-8"))
    by_db: dict[str, list] = {}
    for q in questions:
        by_db.setdefault(q["db_id"], []).append(q)

    totals = {"questions": 0, "gold": 0, "hit": 0, "covered": 0, "selected": 0,
              "rescued": 0, "rescued_gold": 0}
    per_db = {}
    for db_id, items in sorted(by_db.items()):
        path = BIRD / "dev_databases" / db_id / f"{db_id}.sqlite"
        db = Database(str(path), query_timeout=600)
        snapshot = Explorer(db, ExplorationSettings()).explore()
        db.dispose()
        retriever = SchemaRetriever(snapshot)
        names = {t.name.lower() for t in snapshot.tables}
        stats = {k: 0 for k in totals}
        for q in items:
            gold = gold_tables(q["SQL"]) & names
            if not gold:
                continue
            ctx = retrieve(retriever, q)
            chosen = {t.name.lower() for t in ctx.tables}
            # Tables only the vector layer added: retrieve again with the
            # vector similarity switched off and take the difference.
            index = retriever._vector_index
            index.similarity = lambda tokens: {}
            try:
                lexical = retrieve(retriever, q)
            finally:
                del index.similarity
            rescued = chosen - {t.name.lower() for t in lexical.tables}
            stats["questions"] += 1
            stats["gold"] += len(gold)
            stats["hit"] += len(gold & chosen)
            stats["covered"] += int(gold <= chosen)
            stats["selected"] += len(chosen)
            stats["rescued"] += len(rescued)
            stats["rescued_gold"] += len(rescued & gold)
        per_db[db_id] = stats
        for k in totals:
            totals[k] += stats[k]
        print(db_id, stats, file=sys.stderr, flush=True)

    report = {
        "variant": args.variant,
        "evidence": "hint" in params and not args.no_evidence,
        "hops": args.hops,
        "code_root": str(Path(args.code_root).resolve()),
        "totals": totals,
        "table_recall": round(totals["hit"] / totals["gold"], 4),
        "all_gold_covered": round(totals["covered"] / totals["questions"], 4),
        "mean_selected": round(totals["selected"] / totals["questions"], 3),
        "per_db": per_db,
    }
    Path(args.out).write_text(json.dumps(report, indent=1))
    print(json.dumps({k: report[k] for k in ("variant", "table_recall", "all_gold_covered", "mean_selected")}),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
