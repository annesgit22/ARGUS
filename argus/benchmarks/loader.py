"""Loading the BIRD and Spider benchmarks.

Both ship as a directory of SQLite databases plus a JSON file of questions.
Their layouts differ slightly, so this module detects which one it is looking
at and normalises both into the same :class:`BenchmarkExample`.

Expected layouts
----------------
Spider::

    spider/
      database/<db_id>/<db_id>.sqlite
      dev.json          # {db_id, question, query}
      tables.json       # optional; ARGUS does not need it

BIRD::

    bird/
      dev_databases/<db_id>/<db_id>.sqlite
      dev.json          # {db_id, question, SQL, evidence, difficulty}

The point of ARGUS is that ``tables.json`` and the column descriptions are
*not* required: the explorer derives the schema itself. They are ignored even
when present, so a benchmark run measures what the system actually discovers.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

log = logging.getLogger("argus.benchmarks")

# Directories that hold the per-database folders, in the order we look.
_DB_DIR_NAMES = (
    "database",        # Spider
    "dev_databases",   # BIRD dev
    "train_databases", # BIRD train
    "databases",
    "test_database",
)

_QUESTION_FILE_NAMES = (
    "dev.json",
    "dev_20240627/dev.json",
    "train.json",
    "test.json",
    "validation.json",
)


@dataclass
class BenchmarkExample:
    """One question from a benchmark, normalised across BIRD and Spider."""

    db_id: str
    question: str
    gold_sql: str
    evidence: str = ""
    difficulty: str = ""
    index: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "db_id": self.db_id,
            "question": self.question,
            "gold_sql": self.gold_sql,
            "evidence": self.evidence,
            "difficulty": self.difficulty,
        }


@dataclass
class Benchmark:
    """A loaded benchmark: its databases and its questions."""

    name: str
    root: Path
    database_dir: Path
    databases: dict[str, Path] = field(default_factory=dict)
    examples: list[BenchmarkExample] = field(default_factory=list)

    def database_path(self, db_id: str) -> Path | None:
        return self.databases.get(db_id)

    def by_database(self) -> dict[str, list[BenchmarkExample]]:
        grouped: dict[str, list[BenchmarkExample]] = {}
        for example in self.examples:
            grouped.setdefault(example.db_id, []).append(example)
        return grouped

    def filter(
        self,
        *,
        db_ids: list[str] | None = None,
        limit: int | None = None,
        difficulty: str | None = None,
    ) -> list[BenchmarkExample]:
        chosen = self.examples
        if db_ids:
            wanted = {d.lower() for d in db_ids}
            chosen = [e for e in chosen if e.db_id.lower() in wanted]
        if difficulty:
            chosen = [e for e in chosen if e.difficulty.lower() == difficulty.lower()]
        # Keep only questions whose database is actually present on disk.
        chosen = [e for e in chosen if e.db_id in self.databases]
        if limit is not None:
            chosen = chosen[:limit]
        return chosen

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "root": str(self.root),
            "database_count": len(self.databases),
            "example_count": len(self.examples),
            "databases": sorted(self.databases),
        }


def detect_kind(root: Path) -> str:
    """Return ``'bird'``, ``'spider'``, or ``'unknown'`` for a benchmark root."""
    if (root / "dev_databases").is_dir() or (root / "train_databases").is_dir():
        return "bird"
    if (root / "database").is_dir():
        return "spider"
    return "unknown"


def find_databases(root: Path) -> tuple[Path, dict[str, Path]]:
    """Locate the ``.sqlite`` file for every database under ``root``."""
    for name in _DB_DIR_NAMES:
        candidate = root / name
        if candidate.is_dir():
            return candidate, _scan_database_dir(candidate)
    # Fall back to treating the root itself as the database directory.
    return root, _scan_database_dir(root)


def _scan_database_dir(directory: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    # Layout A: <dir>/<db_id>/<db_id>.sqlite
    for child in sorted(directory.iterdir()):
        if not child.is_dir():
            continue
        matches = sorted(
            [*child.glob("*.sqlite"), *child.glob("*.sqlite3"), *child.glob("*.db")]
        )
        if not matches:
            continue
        exact = [m for m in matches if m.stem == child.name]
        found[child.name] = exact[0] if exact else matches[0]

    # Layout B: <dir>/<db_id>.sqlite
    for pattern in ("*.sqlite", "*.sqlite3", "*.db"):
        for path in sorted(directory.glob(pattern)):
            found.setdefault(path.stem, path)

    return found


def find_question_file(root: Path, explicit: Path | None = None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    for name in _QUESTION_FILE_NAMES:
        candidate = root / name
        if candidate.is_file():
            return candidate
    # Last resort: any top-level JSON that looks like a question list.
    for candidate in sorted(root.glob("*.json")):
        if candidate.name in {"tables.json", "schema.json"}:
            continue
        return candidate
    return None


def parse_examples(payload: Any) -> list[BenchmarkExample]:
    """Normalise a benchmark's JSON into examples, tolerating both formats."""
    if isinstance(payload, dict):
        for key in ("data", "examples", "questions"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            payload = []
    if not isinstance(payload, list):
        return []

    examples: list[BenchmarkExample] = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            continue
        db_id = item.get("db_id") or item.get("database") or item.get("db")
        question = item.get("question") or item.get("question_text") or item.get("nl")
        gold = (
            item.get("SQL")           # BIRD
            or item.get("query")      # Spider
            or item.get("sql")
            or item.get("gold_sql")
            or ""
        )
        if not db_id or not question:
            continue
        examples.append(
            BenchmarkExample(
                db_id=str(db_id),
                question=str(question).strip(),
                gold_sql=str(gold).strip() if isinstance(gold, str) else "",
                evidence=str(item.get("evidence") or "").strip(),
                difficulty=str(item.get("difficulty") or "").strip(),
                index=index,
            )
        )
    return examples


def load_benchmark(
    root: Path | str, *, questions: Path | str | None = None, name: str | None = None
) -> Benchmark:
    """Load a Spider or BIRD benchmark directory."""
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Benchmark root is not a directory: {root}")

    kind = detect_kind(root)
    database_dir, databases = find_databases(root)
    if not databases:
        raise FileNotFoundError(
            f"No SQLite databases found under {root}. Expected a directory such as "
            f"'database/' (Spider) or 'dev_databases/' (BIRD)."
        )

    question_path = find_question_file(root, Path(questions).expanduser() if questions else None)
    examples: list[BenchmarkExample] = []
    if question_path is not None:
        try:
            with question_path.open(encoding="utf-8") as handle:
                examples = parse_examples(json.load(handle))
        except (OSError, ValueError) as err:
            log.warning("Could not read questions from %s: %s", question_path, err)
    else:
        log.warning("No question file found under %s; databases only.", root)

    return Benchmark(
        name=name or kind if kind != "unknown" else (name or root.name),
        root=root,
        database_dir=database_dir,
        databases=databases,
        examples=examples,
    )


def iter_databases(benchmark: Benchmark) -> Iterator[tuple[str, Path]]:
    for db_id in sorted(benchmark.databases):
        yield db_id, benchmark.databases[db_id]
