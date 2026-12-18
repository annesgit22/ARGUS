"""End-to-end execution accuracy on BIRD / Spider dev, with the real LLM.

Runs ``argus.benchmarks.evaluate.evaluate_execution`` for one code version,
one database per worker process, and aggregates the results. Every worker
gets its own empty state directory, so systems never share learned memory.
Finished databases are kept, so an interrupted run resumes where it stopped.

Usage::

    python bench/execution_suite.py --code-root D:\\ARGUS --benchmark bird \\
        --out-dir reports/exec/new_bird [--variant default|retrieval-v1] \\
        [--sample N --seed 0] [--workers 8]

``--variant retrieval-v1`` runs the given code with the original retrieval
behaviour (one hop of graph expansion, evidence hint not used for table
selection; the hint still reaches SQL generation). Used for the ablation that
separates the exploration fixes from the retrieval changes.

``--sample N`` evaluates a fixed, seeded random sample of N questions (the
same N for every code version given the same seed) instead of all of them.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOTS = {
    "bird": Path(r"D:\databases\bird"),
    "spider": Path(r"D:\databases\downloaded\spider\spider_data"),
}
QUESTIONS = {
    "bird": ROOTS["bird"] / "dev_20240627" / "dev.json",
    "spider": ROOTS["spider"] / "dev.json",
}


def _selected(benchmark: str, sample: int | None, seed: int) -> dict[str, list[int]]:
    """Question positions (in the dev file) to evaluate, grouped by database."""
    items = json.loads(QUESTIONS[benchmark].read_text(encoding="utf-8"))
    positions = list(range(len(items)))
    if sample is not None and sample < len(positions):
        positions = sorted(random.Random(seed).sample(positions, sample))
    grouped: dict[str, list[int]] = defaultdict(list)
    for pos in positions:
        grouped[items[pos]["db_id"]].append(pos)
    return dict(grouped)


# --------------------------------------------------------------------- worker


def _worker(args: argparse.Namespace) -> int:
    os.environ["ARGUS_STATE_DIR"] = str(Path(args.state_dir).resolve())
    sys.path.insert(0, str(Path(args.code_root).resolve()))

    from argus.agents import llm
    from argus.benchmarks.evaluate import evaluate_execution
    from argus.benchmarks.loader import load_benchmark

    usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "llm_seconds": 0.0}
    original_complete = llm.DeepSeekClient.complete

    def counted(self, system, user, *, json_mode=False):
        started = time.monotonic()
        response = original_complete(self, system, user, json_mode=json_mode)
        usage["calls"] += 1
        usage["prompt_tokens"] += response.prompt_tokens
        usage["completion_tokens"] += response.completion_tokens
        usage["llm_seconds"] += time.monotonic() - started
        return response

    llm.DeepSeekClient.complete = counted

    if args.variant == "retrieval-v1":
        from argus.agents.retriever import SchemaRetriever

        original_retrieve = SchemaRetriever.retrieve

        def retrieve_v1(self, question, *, hint="", expansion_hops=None, **kwargs):
            return original_retrieve(self, question, expansion_hops=1, **kwargs)

        SchemaRetriever.retrieve = retrieve_v1

    root = ROOTS[args.benchmark]
    benchmark = load_benchmark(root, questions=QUESTIONS[args.benchmark])
    wanted = set(json.loads(args.positions))
    examples = [e for e in benchmark.examples if e.db_id == args.db]
    # Example.index is the question's position in the dev file.
    benchmark.examples = [e for e in examples if e.index in wanted]
    if len(benchmark.examples) != len(wanted):
        raise SystemExit(f"{args.db}: expected {len(wanted)} questions, "
                         f"found {len(benchmark.examples)}")

    started = time.monotonic()
    report = evaluate_execution(benchmark, db_ids=[args.db], use_evidence=True)
    report["wall_seconds"] = round(time.monotonic() - started, 2)
    report["usage"] = usage
    import argus

    report["argus_package"] = str(Path(argus.__file__).resolve().parent)
    Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


# ----------------------------------------------------------------- aggregate


def _aggregate(out_dir: Path, meta: dict) -> dict:
    examples, usage = [], defaultdict(float)
    wall = 0.0
    for path in sorted((out_dir / "per_db").glob("*.json")):
        report = json.loads(path.read_text(encoding="utf-8"))
        examples.extend(report["examples"])
        for key, value in report["usage"].items():
            usage[key] += value
        wall = max(wall, report["wall_seconds"])

    def score(rows):
        n = len(rows)
        return {
            "total": n,
            "correct": sum(r["correct"] for r in rows),
            "executed": sum(r["executed"] for r in rows),
            "execution_accuracy": round(sum(r["correct"] for r in rows) / n, 4) if n else 0.0,
            "executable_rate": round(sum(r["executed"] for r in rows) / n, 4) if n else 0.0,
        }

    by_difficulty, by_db = defaultdict(list), defaultdict(list)
    for r in examples:
        by_difficulty[r.get("difficulty") or "n/a"].append(r)
        by_db[r["db_id"]].append(r)
    n = len(examples) or 1
    packages = sorted({
        json.loads(p.read_text(encoding="utf-8")).get("argus_package", "?")
        for p in (out_dir / "per_db").glob("*.json")
    })
    return {
        **meta,
        "argus_packages": packages,
        "overall": score(examples),
        "by_difficulty": {k: score(v) for k, v in sorted(by_difficulty.items())},
        "by_database": {k: score(v) for k, v in sorted(by_db.items())},
        "mean_attempts": round(sum(r["attempts"] for r in examples) / n, 3),
        "self_corrected": sum(1 for r in examples if r["attempts"] > 1),
        "mean_seconds_per_question": round(sum(r["duration_seconds"] for r in examples) / n, 2),
        "usage": dict(usage),
        "examples": sorted(examples, key=lambda r: r["index"]),
    }


# --------------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--code-root", required=True)
    parser.add_argument("--benchmark", choices=sorted(ROOTS), required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--variant", default="default", choices=["default", "retrieval-v1"])
    parser.add_argument("--sample", type=int)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--workers", type=int, default=8)
    # internal: one database in a child process
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--db", help=argparse.SUPPRESS)
    parser.add_argument("--positions", help=argparse.SUPPRESS)
    parser.add_argument("--state-dir", help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        return _worker(args)

    out_dir = Path(args.out_dir).resolve()
    (out_dir / "per_db").mkdir(parents=True, exist_ok=True)
    (out_dir / "logs").mkdir(exist_ok=True)
    selected = _selected(args.benchmark, args.sample, args.seed)
    meta = {
        "benchmark": args.benchmark,
        "code_root": str(Path(args.code_root).resolve()),
        "variant": args.variant,
        "sample": args.sample,
        "seed": args.seed,
        "questions": sum(len(v) for v in selected.values()),
        "databases": len(selected),
    }
    (out_dir / "run.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    def run(db_id: str) -> str:
        out = out_dir / "per_db" / f"{db_id}.json"
        if out.exists():
            return f"{db_id}: already done"
        state = out_dir / "state" / db_id
        state.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".partial")
        cmd = [
            sys.executable, "-W", "ignore", str(Path(__file__).resolve()), "--worker",
            "--code-root", args.code_root, "--benchmark", args.benchmark,
            "--out-dir", str(out_dir), "--variant", args.variant, "--db", db_id,
            "--positions", json.dumps(selected[db_id]),
            "--state-dir", str(state), "--out", str(tmp),
        ]
        with open(out_dir / "logs" / f"{db_id}.log", "w", encoding="utf-8") as log:
            code = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT,
                                   cwd=str(Path(args.code_root).resolve()))
        if code != 0 or not tmp.exists():
            return f"{db_id}: FAILED (exit {code}, see logs/{db_id}.log)"
        tmp.replace(out)
        return f"{db_id}: done ({len(selected[db_id])} questions)"

    # Largest databases first so the slowest worker starts earliest.
    order = sorted(selected, key=lambda d: -len(selected[d]))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for message in pool.map(run, order):
            print(message, flush=True)

    done = {p.stem for p in (out_dir / "per_db").glob("*.json")}
    missing = sorted(set(selected) - done)
    summary = _aggregate(out_dir, meta)
    summary["missing_databases"] = missing
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    o = summary["overall"]
    print(json.dumps({
        "variant": args.variant, "code_root": meta["code_root"], "benchmark": args.benchmark,
        "questions": o["total"], "execution_accuracy": o["execution_accuracy"],
        "executable_rate": o["executable_rate"], "missing_databases": missing,
        "usage": summary["usage"],
    }), flush=True)
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
