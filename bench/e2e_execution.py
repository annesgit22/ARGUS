"""End-to-end BIRD execution benchmark, saved per question and resumable.

Mirrors argus.benchmarks.evaluate.evaluate_execution exactly (same Orchestrator
call, same gold/predicted re-execution, same results_match), and adds:
  * one JSON line per question, written as soon as it is graded;
  * resume: questions already in the output file are skipped;
  * failure classes, so API outages and slow gold SQL are not counted as
    wrong answers by mistake;
  * token counts per question.

Usage (from the ARGUS folder):
    python bench/e2e_execution.py OUT.jsonl DB_ID [DB_ID ...] [--limit N]
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.getcwd())  # run from the ARGUS folder
from argus.benchmarks.evaluate import results_match
from argus.benchmarks.loader import load_benchmark
from argus.agents.memory import Memory
from argus.config import get_settings
from argus.orchestrator import Orchestrator

args = sys.argv[1:]
limit = None
if "--limit" in args:
    i = args.index("--limit")
    limit = int(args[i + 1])
    del args[i : i + 2]
out_path, db_ids = Path(args[0]), args[1:]

settings = get_settings()
assert settings.llm.configured, "No LLM configured"
benchmark = load_benchmark("data/bird/dev_20240627")
examples = benchmark.filter(db_ids=db_ids, limit=limit)

done = set()
if out_path.exists():
    for line in out_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            done.add(json.loads(line)["index"])

memory = Memory(settings.memory_path)
grouped = {}
for ex in examples:
    grouped.setdefault(ex.db_id, []).append(ex)

total = len(examples)
count = len(done)
for db_id, items in grouped.items():
    todo = [e for e in items if e.index not in done]
    if not todo:
        continue
    orchestrator = Orchestrator(str(benchmark.database_path(db_id)), settings=settings, memory=memory)
    try:
        t0 = time.monotonic()
        orchestrator.connect()
        print(f"== {db_id}: explored in {time.monotonic() - t0:.0f}s, {len(todo)} question(s)", flush=True)
        for ex in todo:
            count += 1
            started = time.monotonic()
            rec = {**ex.to_dict(), "predicted_sql": None, "correct": False, "executed": False,
                   "attempts": 0, "attempt_errors": [], "error": None, "failure": None,
                   "prompt_tokens": 0, "completion_tokens": 0}
            try:
                # Azure's per-minute token limit (HTTP 429) is not an answer:
                # wait for the window to reset and ask the question again.
                for wait in range(6):
                    answer = orchestrator.ask(ex.question, hint=ex.evidence, skip_drift_check=True)
                    errs = " ".join(str(a.error) for a in answer.attempts) + str(answer.error)
                    if not ("429" in errs or "RateLimit" in errs) or wait == 5:
                        break
                    print(f"   rate limited on #{ex.index}; waiting 60s (retry {wait + 1}/5)", flush=True)
                    time.sleep(60)
                rec["predicted_sql"] = answer.sql
                rec["attempts"] = len(answer.attempts)
                rec["attempt_errors"] = [a.error for a in answer.attempts]
                rec["executed"] = answer.succeeded
                rec["error"] = answer.error
                for a in answer.attempts:
                    rec["prompt_tokens"] += int(a.usage.get("prompt_tokens", 0) or 0)
                    rec["completion_tokens"] += int(a.usage.get("completion_tokens", 0) or 0)
                if answer.succeeded and ex.gold_sql:
                    gold = orchestrator.db.execute(ex.gold_sql, row_limit=None, timeout=settings.query_timeout)
                    if gold.ok:
                        pred = orchestrator.db.execute(answer.sql or "", row_limit=None, timeout=settings.query_timeout)
                        if pred.ok:
                            rec["correct"] = results_match(pred.rows, gold.rows)
                            if not rec["correct"]:
                                rec["failure"] = "wrong_result"
                        else:
                            rec["failure"] = "predicted_rerun_failed"
                            rec["error"] = pred.error
                    else:
                        rec["failure"] = "gold_failed"
                        rec["error"] = f"Gold SQL failed: {gold.error}"
                elif not answer.succeeded:
                    errs = " ".join(str(e) for e in rec["attempt_errors"] if e)
                    rec["failure"] = "llm_error" if "LLM error" in errs or not answer.attempts else "sql_never_ran"
            except Exception as err:
                rec["error"] = f"{type(err).__name__}: {err}"
                rec["failure"] = "llm_error" if "LLM" in type(err).__name__ else "exception"
            rec["duration_seconds"] = round(time.monotonic() - started, 2)
            with out_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, default=str) + "\n")
            mark = "OK " if rec["correct"] else (rec["failure"] or "?")
            print(f"[{count}/{total}] {db_id} #{ex.index} {ex.difficulty:11} {mark} "
                  f"att={rec['attempts']} tok={rec['prompt_tokens'] + rec['completion_tokens']}", flush=True)
    finally:
        orchestrator.close()
print("DONE", flush=True)
