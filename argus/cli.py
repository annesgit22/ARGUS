"""Command-line interface.

    python -m argus serve                       start the web UI
    python -m argus explore <db>                explore and print what was found
    python -m argus ask <db> "question"         answer one question
    python -m argus drift <db>                  check for schema drift
    python -m argus drift-setup [<db>]          print the PostgreSQL trigger SQL
    python -m argus memory [<db>]               inspect persistent memory
    python -m argus bench discovery <root>      score relationship discovery
    python -m argus bench execution <root>      score execution accuracy
    python -m argus demo                        build a sample database
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .agents.memory import Memory
from .config import get_settings


def _configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)-7s %(name)s  %(message)s",
    )


def _print(payload: object) -> None:
    print(json.dumps(payload, indent=2, default=str))


# ------------------------------------------------------------------ commands


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    print(f"ARGUS is running at http://{args.host}:{args.port}")
    if not get_settings().llm.configured:
        print(
            "  note: DEEPSEEK_API_KEY is not set, so SQL generation is disabled.\n"
            "        Exploration, the schema graph, memory, and drift detection "
            "all still work."
        )
    uvicorn.run(
        "argus.web.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info" if args.verbose else "warning",
    )
    return 0


def cmd_explore(args: argparse.Namespace) -> int:
    from .db import Database
    from .agents.explorer import Explorer

    settings = get_settings()
    database = Database(args.database, query_timeout=settings.query_timeout)
    snapshot = Explorer(database, settings.exploration).explore(
        progress=(lambda m, f: print(f"  [{f:5.0%}] {m}", file=sys.stderr))
        if args.verbose
        else None
    )

    memory = Memory(settings.memory_path)
    memory.save_snapshot(snapshot, url=database.url)
    written = memory.record_snapshot_hypotheses(snapshot)

    if args.json:
        _print(snapshot.to_dict())
        return 0

    declared = sum(1 for r in snapshot.relationships if r.declared)
    print(f"\n{snapshot.database_id}  ({snapshot.dialect})")
    print(f"  {len(snapshot.tables)} tables, {snapshot.column_count} columns, "
          f"{sum(t.row_count for t in snapshot.tables):,} rows")
    print(f"  explored in {snapshot.duration_seconds:.2f}s, "
          f"fingerprint {snapshot.fingerprint}")
    print(f"  {written} hypotheses written to memory\n")

    print("TABLES")
    for table in snapshot.tables:
        pk = f"  pk=({', '.join(table.primary_key)})" if table.primary_key else ""
        print(f"  {table.name:<28} {table.row_count:>10,} rows  "
              f"{len(table.columns):>3} cols{pk}")

    print(f"\nRELATIONSHIPS  ({declared} declared, "
          f"{len(snapshot.relationships) - declared} inferred)")
    for rel in snapshot.relationships:
        tag = "declared" if rel.declared else f"inferred {rel.confidence:.2f}"
        print(f"  {rel.key:<58} [{tag}]")
        if args.verbose and rel.notes:
            print(f"      {rel.notes}")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    from .orchestrator import Orchestrator

    orchestrator = Orchestrator(args.database)
    # One question, then exit: connect() has just checked the catalog, so a
    # DDL listener would have nothing to do.
    orchestrator.connect(force_explore=args.force_explore, listen=False)
    answer = orchestrator.ask(args.question, max_tables=args.max_tables)

    if args.json:
        _print(answer.to_dict())
        return 0 if answer.succeeded else 1

    print(f"\nQ: {answer.question}\n")
    if answer.sql:
        print("SQL")
        print("  " + answer.sql.replace("\n", "\n  "))
    if answer.reasoning:
        print(f"\nREASONING\n  {answer.reasoning}")
    if answer.join_path:
        print(f"\nJOIN PATH\n  {answer.join_path}")
    if answer.assumptions:
        print("\nASSUMPTIONS")
        for item in answer.assumptions:
            print(f"  - {item}")

    if answer.succeeded:
        print(f"\nCONFIDENCE  {answer.confidence:.2f}")
        print(f"\nRESULT  ({answer.row_count} rows"
              f"{', truncated' if answer.truncated else ''})")
        if answer.columns:
            print("  " + " | ".join(answer.columns))
            for row in answer.rows[:25]:
                print("  " + " | ".join("NULL" if v is None else str(v) for v in row))
    else:
        print(f"\nFAILED after {len(answer.attempts)} attempt(s): {answer.error}")

    print("\nTRACE")
    for node in answer.trace.get("nodes", []):
        mark = "ok  " if node["ok"] else "FAIL"
        print(f"  {mark} {node['node']:<14} {node['duration_seconds']:.3f}s  "
              f"{node.get('note') or node.get('error') or ''}")
    return 0 if answer.succeeded else 1


def cmd_drift(args: argparse.Namespace) -> int:
    from .db import Database
    from .agents.drift import DriftDetector

    settings = get_settings()
    database = Database(args.database, query_timeout=settings.query_timeout)
    report = DriftDetector(database, Memory(settings.memory_path)).check(
        invalidate=not args.dry_run
    )
    if args.json:
        _print(report.to_dict())
    else:
        print(report.summary)
        for label, items in (
            ("added tables", report.added_tables),
            ("dropped tables", report.dropped_tables),
            ("added columns", report.added_columns),
            ("dropped columns", report.dropped_columns),
        ):
            if items:
                print(f"  {label}: {', '.join(items)}")
        for change in report.changed_columns:
            target = change["table"] + (f".{change['column']}" if change.get("column") else "")
            print(f"  altered: {target} -- {change['change']}")
        if report.invalidated_hypotheses:
            print(f"  {len(report.invalidated_hypotheses)} hypotheses marked stale")
    return 1 if report.changed else 0


def cmd_drift_setup(args: argparse.Namespace) -> int:
    """Print (never run) the event-trigger SQL, and optionally check a database.

    ARGUS is read-only, so installing the triggers is left to an
    administrator: ``psql -U postgres -d <db> -f <file>``.
    """
    from .agents.drift_listener import (
        SETUP_SQL_PATH,
        TriggerCheckError,
        missing_triggers,
        setup_sql,
        uninstall_sql,
    )

    if not args.database:
        print(uninstall_sql() if args.uninstall else setup_sql())
        return 0

    from .db import Database

    database = Database(args.database)
    try:
        if not database.dialect.startswith("postgres"):
            print(f"{database.database_id} is {database.dialect}: live drift detection is "
                  "PostgreSQL-only; the catalog is checked before every question.")
            return 0
        missing = missing_triggers(database)
    except TriggerCheckError as err:
        print(f"{database.database_id}: could not check for the event triggers: {err}")
        return 2
    finally:
        database.dispose()
    path = SETUP_SQL_PATH
    name = database.engine.url.database
    if not missing:
        print(f"{database.database_id}: ARGUS event triggers are installed; "
              "drift is detected live.")
        return 0
    print(f"{database.database_id}: missing event trigger(s): {', '.join(missing)}.")
    print("Ask a database administrator (superuser) to run, once:\n")
    print(f"  psql -U postgres -d {name} -f \"{path}\"")
    return 1


def cmd_memory(args: argparse.Namespace) -> int:
    settings = get_settings()
    memory = Memory(settings.memory_path)

    if not args.database:
        databases = memory.known_databases()
        if args.json:
            _print(databases)
            return 0
        if not databases:
            print(f"No databases in memory ({settings.memory_path}).")
            return 0
        print(f"Memory: {settings.memory_path}\n")
        for entry in databases:
            print(f"  {entry['database_id']:<28} {entry['dialect']:<12} "
                  f"{entry['hypothesis_count']:>5} hypotheses  "
                  f"last explored {entry['last_explored_at']}")
        return 0

    stats = memory.stats(args.database)
    if args.json:
        _print({
            "stats": stats,
            "hypotheses": [h.to_dict() for h in memory.hypotheses(args.database)],
            "recent_queries": memory.recent_queries(args.database),
        })
        return 0

    print(json.dumps(stats, indent=2))
    print("\nHYPOTHESES")
    for hypothesis in memory.hypotheses(args.database, limit=args.limit):
        print(f"  {hypothesis.confidence:.2f}  {hypothesis.status.value:<10} "
              f"{hypothesis.kind.value:<14} {hypothesis.subject}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    from .benchmarks.loader import load_benchmark
    from .benchmarks.evaluate import evaluate_discovery, evaluate_execution, write_report

    benchmark = load_benchmark(args.root, questions=args.questions)
    print(json.dumps(benchmark.summary(), indent=2), file=sys.stderr)

    def progress(message: str) -> None:
        print(f"  {message}", file=sys.stderr)

    if args.mode == "discovery":
        report = evaluate_discovery(
            benchmark,
            db_ids=args.db,
            limit=args.limit,
            direction_sensitive=args.directed,
            progress=progress,
        )
        summary = report["micro"]
        print(f"\n{benchmark.name}: relationship discovery over "
              f"{report['databases_evaluated']} database(s)")
        print(f"  precision {summary['precision']:.3f}   "
              f"recall {summary['recall']:.3f}   f1 {summary['f1']:.3f}")
        print(f"  tp={summary['true_positives']}  fp={summary['false_positives']}  "
              f"fn={summary['false_negatives']}")
    else:
        report = evaluate_execution(
            benchmark,
            db_ids=args.db,
            limit=args.limit,
            use_evidence=not args.no_evidence,
            progress=progress,
        )
        print(f"\n{benchmark.name}: execution accuracy over {report['total']} question(s)")
        print(f"  execution accuracy {report['execution_accuracy']:.3f}")
        print(f"  executable rate    {report['executable_rate']:.3f}")
        print(f"  mean attempts      {report['mean_attempts']:.2f}")

    if args.out:
        path = write_report(report, args.out)
        print(f"\nFull report written to {path}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """Build a small undocumented database to try the system against."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tests.fixtures import build_sales_db

    path = build_sales_db(args.path, documented=args.documented)
    print(f"Sample database written to {path}")
    print(f"Try:  python -m argus explore {path} -v")
    return 0


# -------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="argus",
        description="Agentic self-exploring database intelligence.",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve = subparsers.add_parser("serve", help="Start the web UI.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.set_defaults(func=cmd_serve)

    explore = subparsers.add_parser("explore", help="Explore a database.")
    explore.add_argument("database")
    explore.set_defaults(func=cmd_explore)

    ask = subparsers.add_parser("ask", help="Answer one question.")
    ask.add_argument("database")
    ask.add_argument("question")
    ask.add_argument("--max-tables", type=int, default=8)
    ask.add_argument("--force-explore", action="store_true")
    ask.set_defaults(func=cmd_ask)

    drift = subparsers.add_parser("drift", help="Check for schema drift.")
    drift.add_argument("database")
    drift.add_argument("--dry-run", action="store_true",
                       help="Report drift without marking hypotheses stale.")
    drift.set_defaults(func=cmd_drift)

    drift_setup = subparsers.add_parser(
        "drift-setup",
        help="Print the PostgreSQL event-trigger SQL an administrator installs "
             "for live drift detection, or check whether a database has it.",
    )
    drift_setup.add_argument("database", nargs="?",
                             help="Check this database instead of printing the SQL.")
    drift_setup.add_argument("--uninstall", action="store_true",
                             help="The SQL that removes the triggers.")
    drift_setup.set_defaults(func=cmd_drift_setup)

    memory = subparsers.add_parser("memory", help="Inspect persistent memory.")
    memory.add_argument("database", nargs="?")
    memory.add_argument("--limit", type=int, default=50)
    memory.set_defaults(func=cmd_memory)

    bench = subparsers.add_parser("bench", help="Run a BIRD or Spider evaluation.")
    bench.add_argument("mode", choices=["discovery", "execution"])
    bench.add_argument("root", help="Benchmark root directory.")
    bench.add_argument("--questions", help="Explicit path to the questions JSON.")
    bench.add_argument("--db", action="append", help="Restrict to these db_ids.")
    bench.add_argument("--limit", type=int)
    bench.add_argument("--directed", action="store_true",
                       help="Score relationship direction, not just the column pair.")
    bench.add_argument("--no-evidence", action="store_true",
                       help="Ignore BIRD's evidence field.")
    bench.add_argument("--out", help="Write the full JSON report here.")
    bench.set_defaults(func=cmd_bench)

    demo = subparsers.add_parser("demo", help="Build a sample database.")
    demo.add_argument("--path", default="demo_sales.sqlite")
    demo.add_argument("--documented", action="store_true",
                      help="Include declared foreign keys.")
    demo.set_defaults(func=cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _configure_logging(args.verbose)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as err:
        if args.verbose:
            raise
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
