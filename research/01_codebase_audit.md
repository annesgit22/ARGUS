# 01 — Codebase audit of ARGUS

*Audit date: 2026-12-10. Repo HEAD `3100b35` ("misc", 2026-12-09). Auditor: Claude (Opus 5.5), working with the team.*
*Every claim below names a file and function. Everything under "Observed behaviour" came from a command run on this machine (Windows 11, Python 3.11.9). Nothing is estimated.*

---

## 0. Summary

- ARGUS is a **small, clean, well-tested codebase** (~10k lines of Python, 205 tests passing). The deterministic half works: exploration, FK inference, memory, drift detection, retrieval and the read-only guard.
- **Three things the docs describe are not actually true in the code:**
  1. **The memory is write-only at question time.** Retrieval and SQL generation are built from the *snapshot* (`SchemaSnapshot.relationships`). They never read hypothesis status or confidence. A REFUTED or STALE foreign key is still offered to the LLM with its original confidence. The "learning loop" changes rows in `hypotheses`, but nothing downstream reads those rows except the UI and CLI.
  2. **On SQLite (and on PostgreSQL without triggers), drift triggers a full re-exploration**, not an incremental one (`Orchestrator._node_drift_check` → `Explorer.explore()`). Only the PostgreSQL listener path uses the incremental `apply_schema_changes`/`Explorer.refresh`.
  3. **"Confirmed" means "the SQL ran without an error"** (`Orchestrator._node_reflect`). A query that runs but returns the wrong answer *confirms* every hypothesis it used.
- **Drift detection is structural only, by design.** Data and semantic changes (re-coded categories, unit changes, orphaned keys) are invisible. Our experiment (§4.3) shows these silently invalidate stored hypotheses.
- **Invalidation works at table level.** Renaming one column marks every hypothesis on that table stale. On the demo DB this over-invalidated 5 of 7 entries (§4.3).
- **No benchmark results exist yet** beyond a 4-database synthetic replica check (§4.2). This audit adds the first discovery numbers on real Spider/BIRD dev DBs (§4.4).

---

## 1. Repository map

```
argus/
  __main__.py, cli.py         CLI: serve | explore | ask | drift | drift-setup | memory | bench | demo
  config.py                   all settings from env vars (ARGUS_*), DEEPSEEK_API_KEY
  db.py                       Database: SQLAlchemy engine, read-only connection, sqlglot guard, timeouts
  models.py                   dataclasses: TableProfile, ColumnProfile, Relationship, SchemaSnapshot,
                              Hypothesis{Kind,Status}, DriftReport, RetrievedContext
  orchestrator.py             Orchestrator.connect()/ask(); LangGraph StateGraph; confidence formula
  pipeline.py                 dependency-free fallback StateGraph engine
  agents/
    explorer.py   (1117 LOC)  Explorer.explore()/refresh(): profiling + FK inference
    naming.py                 tokenise/singularise/name_similarity for FK naming evidence
    schema_graph.py           SchemaGraph (NetworkX): join_path, expand, bridge
    memory.py                 Memory: SQLite store of databases/hypotheses/fingerprints/query_log
    drift.py                  structural_snapshot, DriftDetector.check, apply_schema_changes
    drift_listener.py         SchemaChangeListener: psycopg LISTEN argus_schema_drift
    retriever.py              SchemaRetriever: BM25 + graph expansion + vector rescue
    vector_index.py           FAISS over hashed bag-of-token embeddings (no model)
    generator.py              SQLGenerator: one LLM call + error-driven repair loop
    llm.py                    DeepSeekClient (OpenAI-compatible) / NullClient
  benchmarks/loader.py, evaluate.py   Spider/BIRD loaders; discovery P/R/F1; execution accuracy
  sql/postgres_drift_triggers*.sql    event triggers -> pg_notify
  web/app.py + static/index.html      FastAPI + single-page UI
demo/        separate demo backend (airline DB seed, SSE drift events, simulate-drift)
tests/       test_argus.py (1340 LOC), test_live_drift.py (Postgres-only, skipped here), fixtures
liquid-glass-ui/   (untracked) React front end over the same APIs; not audited further
```

**Entry points:** `python -m argus <cmd>` (`argus/cli.py`), `python run.py` (web, `argus/web/app.py`), `python demo/run.py` (demo backend).

**Query path** (`orchestrator.py::_build_pipeline`): `drift_check → retrieve → (no tables → END) → generate → reflect → END`. It runs on a real `langgraph.graph.StateGraph` (langgraph 0.2.76 installed), with `pipeline.StateGraph` as the fallback. The module docstring lists a `validate` node, **but there is none**: validation lives inside `generate`.

**Connect path** (`Orchestrator._connect`): load the snapshot from memory → `DriftDetector.check()` → reuse if unchanged, else full `Explorer.explore()` → `save_snapshot` + `record_snapshot_hypotheses`. On PostgreSQL it then starts `SchemaChangeListener` if the triggers are installed (`_start_listener`).

---

## 2. Status of each of the 8 pipelines

Legend: **I** = implemented and working (tested or run here) · **P** = partially implemented · **D** = designed only (in slides or docs, no code).

| # | Pipeline (as in the abstract) | Status | Evidence (file → function) | Notes |
|---|---|---|---|---|
| 1 | Database Exploration | **I** | `explorer.py::Explorer.explore`, `_introspect_tables`, `_profile_table`, `_infer_relationships`, `_score`, `_keep_best`, `_drop_weaker_directions`, `integer_density`, `inclusion_evidence_factor`; `naming.py::name_similarity` | Single-column FKs only. Composite keys are acknowledged as future work (design deck, slide 30). Blind mode exists (`use_declared=False`). |
| 2 | Schema Graph & Memory | **I (graph) / P (memory)** | `schema_graph.py::SchemaGraph`; `memory.py::Memory.upsert_hypothesis`, `record_snapshot_hypotheses`, `mark_confirmed`, `mark_refuted`, `mark_stale` | Only 3 of the 5 `HypothesisKind`s are ever written (PRIMARY_KEY, VALUE_DOMAIN, FOREIGN_KEY). COLUMN_ROLE and JOIN_PATH are defined in `models.py` but never produced. **Hypothesis status is never read by retrieval or generation** (grep: `memory.hypotheses(` is called only in `cli.py` and `orchestrator.knowledge_report/explain_relationship`). `query_log` is recorded but never reused (no few-shot, no cache). |
| 3 | Schema-RAG Retrieval | **I** | `retriever.py::SchemaRetriever.score_tables/retrieve/render_schema`; `vector_index.py::VectorIndex` | Fully deterministic. The "vector" layer uses hashed token embeddings in FAISS, not a semantic embedding model, so it catches token overlap, not true synonyms. The design deck calls M4 "Hybrid", but it uses no LLM. |
| 4 | Schema Understanding | **D (folded in)** | — | No separate module. Its stated role (identify the needed elements via semantic reasoning) is covered by retrieval plus the single generation prompt. |
| 5 | SQL Generation | **I, but not run here** | `generator.py::SQLGenerator.generate`, `SYSTEM_PROMPT`, `USER_TEMPLATE` | Needs `DEEPSEEK_API_KEY`. None is configured, so it was **not executed** in this audit. The prompt includes per-FK confidence and tells the model to flag joins below 0.75. |
| 6 | Validation & Self-Correction | **P** | `db.py` (read-only connection, sqlglot single-SELECT guard, row cap, timeout); `generator.py::_repair_hint`, repair loop in `generate` | Validation is **execution-error-driven only**. There is no semantic check (result plausibility, empty-result check, cross-check against join evidence). A query that runs but is wrong passes. |
| 7 | Schema Drift Detection | **I (structural)** | `drift.py::structural_snapshot`, `DriftDetector.check/_diff_table`, `apply_schema_changes`; `drift_listener.py::SchemaChangeListener`; `sql/postgres_drift_triggers.sql` | SQLite path run here. PostgreSQL path **not executed** (no local Postgres; `tests/test_live_drift.py` is skipped without `ARGUS_TEST_PG_URL`). Data and value drift are excluded by design. Invalidation works at table level. Incremental refresh is used only by the listener path. |
| 8 | Reasoning Engine & Decision Trace | **P** | `orchestrator.py::_LangGraphPipeline._traced` (per-node timing and notes), `Answer`, `_confidence`; LLM returns reasoning/join_path/assumptions as JSON | The trace is real and detailed. Confidence is a hand-set formula: `(0.55·min-join-conf + 0.45·LLM self-reported conf)·0.9^(repairs)`. It is **not calibrated** and has not been evaluated. There is no abstention: the system always answers when the SQL executes. |

Also present: a read-only safety layer that really is enforced three times (`db.py`); benchmark harnesses (`benchmarks/evaluate.py::run_discovery`, execution accuracy); a web UI and a demo backend with SSE drift events (`demo/backend.py::sse_events`, `simulate_drift`).

---

## 3. Project documents vs code: where they disagree

Documents read: `README.md`, `design_v2_bw.pptx` (34 slides; same deck as `design_presentation.pdf`), `old_presentation/ABSTRACT PPT.pdf.pdf`, `old_presentation/ARGUS_Intermediate_Presentation.pptx`, `old_presentation/contents.md`.

| # | Claim (source) | What the code does | Severity |
|---|---|---|---|
| D1 | Sequence diagram: Schema-RAG "read graph, **hypotheses**" from Memory (deck slide 17). README: memory is "reused on later questions" and beliefs are revised. | The retriever is built from `SchemaSnapshot` in `Orchestrator._install`. Hypothesis status and confidence never feed back. Refuted or stale beliefs keep being used. | **High.** This is the core claimed contribution. |
| D2 | "Knowledge updated the moment the schema changes, touching only what changed" (slide 31). README: "re-explores only the ones that actually changed". | True only for the PostgreSQL listener path. The SQLite / per-question path and the connect-time path run a **full** `Explorer.explore()` (`_node_drift_check`, `_connect`). | Medium |
| D3 | Hypothesis kinds include "column role, … join path" (slide 11). | Never written. | Low |
| D4 | Drift Dashboard: "**Query impact**: how many saved queries a change affects", "**Review** pending changes before re-exploration" (slide 27). | No such feature in `argus/web`, `demo/` or `liquid-glass-ui/src` (grep for impact/affected/pending found nothing). The query log has no dependency tracking. | Medium. Interestingly, this is exactly the gap §4.3 points at. |
| D5 | "Vector Database (ChromaDB/FAISS)" (abstract slide 12; brief). | FAISS only, with hashed token vectors. No ChromaDB anywhere in the code. | Low |
| D6 | Pipeline "drift_check → retrieve → generate → **validate** → reflect" (`orchestrator.py` docstring). | There is no `validate` node. Validation is inside `generate`. | Low |
| D7 | M4 Schema-RAG is "Hybrid"; "Schema Understanding (Hybrid)" is a separate pipeline (abstract). | Retrieval is fully deterministic. Schema Understanding has no module. | Low |
| D8 | "187 tests, all passing" (README). | 205 passed, 2 skipped (run below). The doc is just out of date. | Trivial |
| D9 | "Measured results … precision 1.000 recall 1.000" "against four faithful replicas of real Spider schemas" (README). | That is accurate as stated, but the replicas are hand-built fixtures (`tests/spider_fixtures.py`), not the Spider files. On real Spider/BIRD dev the numbers are different (§4.4). | **High** if quoted as a Spider result |
| D10 | "Adaptive self-correction through schema-aware validation" (abstract). | Repair hints are keyed on error-message substrings (`_repair_hint`). It is schema-aware only for "no such column" (lists the columns). | Low–Medium |
| D11 | Confidence "0.94 (high — FK constraint + naming match + value overlap all agree)" (abstract example). | That is an illustrative number. The real formula is in `_confidence`, with no calibration study. | Medium if presented as measured |
| D12 | Deck datasets slide: messy mutations ("Rename FK columns, Drop constraints, Add orphan columns"), real messy DBs (MusicBrainz, IMDb, Enron). | No mutation tooling exists in `argus/` (`tests/fixtures.py::apply_drift` is a fixed 4-statement test mutation). This research adds `research/experiments/drift_staleness.py`. | Medium (planned, not built) |
| D13 | Abstract scope: "relational databases (PostgreSQL)". | SQLite is the better-tested path. PostgreSQL live drift is untested in this environment. | Low |

---

## 4. Observed behaviour (real runs)

### 4.1 Test suite
```
$ python -m pytest tests/ -q
205 passed, 2 skipped, 1 warning in 29.25s
```
The 2 skipped tests are in `tests/test_live_drift.py` (`skipif(not PG_ADMIN_URL, reason="set ARGUS_TEST_PG_URL to run")`).

### 4.2 Demo database: explore and ask
```
$ python -m argus demo --path demo_sales.sqlite
$ python -m argus explore demo_sales.sqlite
demo_sales  (sqlite)
  6 tables, 23 columns, 55 rows
  explored in 0.06s, fingerprint 6bef347bfded7e2ad54f2814b7b72a10
  34 hypotheses written to memory
RELATIONSHIPS  (0 declared, 5 inferred)
  employees.region_code->regions.region_code                 [inferred 0.98]
  order_items.order_id->orders.order_id                      [inferred 0.78]
  order_items.product_id->products.product_id                [inferred 0.78]
  orders.customer_id->customers.customer_id                  [inferred 0.78]
  employees.manager_id->employees.employee_id                [inferred 0.66]

$ python -m argus ask demo_sales.sqlite "Which customers bought which products?"
FAILED after 0 attempt(s): SQL generation needs a configured LLM. Set DEEPSEEK_API_KEY.
TRACE
  ok   drift_check    0.016s  no drift
  ok   retrieve       0.000s  selected 4 table(s): products, customers, order_items, orders
  ok   generate       0.000s  LLM unavailable
  ok   reflect        0.000s  nothing to reflect on
```
This matches the README exactly. Retrieval correctly pulls in the bridge tables `orders` and `order_items`. **SQL generation was not run (no API key, by team decision).**

*Side effect to note:* this run wrote to the repo's `.argus/memory.sqlite` (gitignored). All later experiments use temporary memory files.

### 4.3 Drift → staleness experiment on the demo DB

Script: `research/experiments/drift_staleness.py`. Raw output: `research/experiments/results/demo_sales.json`. The method is described in the script docstring. In short: explore → memory; apply one mutation; run ARGUS's own `DriftDetector.check()`; compare against a fresh re-exploration of the mutated DB as ground truth.

| Mutation | Drift detected? | Hypotheses truly invalid | Marked stale | **Missed** (silent) | **Over-invalidated** |
|---|---|---|---|---|---|
| none (control) | no | 0 | 0 | 0 | 0 |
| rename FK child column | yes | 2 | 7 | 0 | 5 |
| rename parent table | yes | 6 | 6 | 0 | 0 |
| drop a non-key column | yes | 1 | 7 | 0 | 6 |
| add a column | yes | 0 | 0 | 0 | 0 |
| re-code a category column (data only) | **no** | 1 | 0 | **1** | 0 |
| rescale a numeric column ×100 (data only) | **no** | 1 | 0 | **1** | 0 |
| orphan 30% of an FK child column (data only) | **no** | 1 | 0 | **1** | 0 |
| new category value in 30% of rows (data only) | **no** | 1 | 0 | **1** | 0 |

(34 hypotheses in total. The demo DB has no gold SQL, so the cached-query columns are empty here. See §4.5.)

**Reading:** (a) structural changes are always caught, but table-level granularity throws away valid knowledge; (b) every data-level change goes unnoticed, and the invalid belief stays in memory as if it were valid. This is a demonstrated failure, not an argument. The scale-up on Spider/BIRD is in §4.5.

### 4.4 Relationship discovery on real Spider / BIRD dev (blind mode)

Data: Spider (`spider_data.zip`, official Google Drive link from the Spider site), the 20 databases used by `dev.json`. BIRD dev (`dev.zip` from bird-bench.oss-cn-beijing.aliyuncs.com, the `dev_20240627` release), 11 DBs. Ground truth = the FKs the benchmark declares. The explorer runs with them hidden.

```
$ python -m argus bench discovery data/spider/spider_data --db <each of the 20 dev db_ids>
spider: relationship discovery over 20 database(s)
  precision 0.929   recall 0.825   f1 0.874        (macro: P 0.926 R 0.772 F1 0.798)
  tp=52  fp=4  fn=11                               total exploration time 1.6 s

$ python -m argus bench discovery data/bird/dev_20240627
bird: relationship discovery over 11 database(s)
  precision 0.705   recall 0.644   f1 0.673        (macro: P 0.776 R 0.711 F1 0.648)
  tp=67  fp=28  fn=37                              total exploration time 99 s
```
Raw output: `research/experiments/results/discovery_{spider,bird}_dev.json`.

**What fails, from the per-database output:**
- *Non-matching names with integer keys*: Spider `flight_2` (`flights.SourceAirport/DestAirport → airports.AirportCode`), `tvshow` (`Cartoon.Channel → TV_Channel.id`), `wta_1` (`matches.winner_id/loser_id → players.player_id`).
- *Many columns pointing at one key*: BIRD `european_football_2` has 22 `home/away_player_1..11 → player.player_api_id` FKs. ARGUS keeps only the best parent per column and found 8 of 31.
- *Text-ID link columns*: BIRD `student_club` (`link_to_event → event.event_id`, …), 1 of 8 found.
- *Dense integer coincidence on large tables*: BIRD `codebase_community`, `formula_1`, `european_football_2` give spurious `x.id ↔ y.some_id` pairs.
- *Ground truth is incomplete*: several BIRD "false positives" look like real but undeclared relationships, e.g. `debit_card_specializing`: `transactions_1k.customerid → customers.customerid`, `transactions_1k.gasstationid → gasstations.gasstationid`; `card_games`: `cards.setcode → sets.code`. So **BIRD precision is a lower bound**. A paper would need a manually checked ground truth.

**Correction to the README:** the "precision 1.000 recall 1.000" result is on 4 hand-built replicas. On the real Spider dev databases, discovery is P 0.93 / R 0.83. On BIRD dev it is P 0.71 / R 0.64.

### 4.5 Drift → staleness on Spider dev, with gold SQL as a "verified query cache"

Script: `research/experiments/drift_staleness.py --root data/spider/spider_data --kind spider --only-with-gold` (seed 7). Raw output: `results/drift_spider_dev.json`. There are 20 DBs, and each mutation is applied separately to a pristine copy. The 1,034 dev gold queries stand in for a cache of verified question→SQL pairs, as kept by systems like Snowflake's Verified Query Repository or Vanna's training pairs. They are executed before and after each mutation.

| Mutation | DBs | Drift detected | Hyps (total) | Truly invalid | Marked stale | **Missed** | **Over-invalidated** | Cached SQL: errors after | **Runs, different result** | Same |
|---|---|---|---|---|---|---|---|---|---|---|
| none (control) | 20 | 0/20 | 475 | 0 | 0 | 0 | 0 | 0 | 0 | 1034 |
| rename FK child column | 19 | 19/19 | 447 | 41 | 125 | 0 | 84 | 237 | 14 | 721 |
| rename parent table | 19 | 19/19 | 447 | 121 | 121 | 0 | 0 | 465 | 0 | 507 |
| drop a non-key column | 16 | 16/16 | 410 | 13 | 116 | 0 | 103 | 97 | 2 | 736 |
| add a column | 20 | 20/20 | 475 | 0 | 0 | 0 | 0 | 0 | 3 | 1031 |
| re-code category values *(data)* | 20 | **0/20** | 475 | 20 | 0 | **20** | 0 | 0 | **150** | 884 |
| rescale numeric ×100 *(data)* | 17 | **0/17** | 380 | 14 | 0 | **14** | 0 | 0 | **79** | 767 |
| orphan 30% of FK child *(data)* | 17 | **0/17** | 428 | 24 | 0 | **24** | 0 | 0 | 119 | 653 |
| new value in 30% of rows *(data)* | 20 | **0/20** | 475 | 18 | 0 | **18** | 0 | 0 | 112 | 922 |

Mutations that couldn't be applied were skipped. For example, SQLite refuses `DROP COLUMN` on a column named in a declared FK or index, and `tvshow` had no inferred FK to target. The full list is in the JSON.

**How to read the cached-SQL columns.** For *re-code* and *rescale*, the real-world meaning is unchanged, so every "runs, different result" is a **silently wrong cached answer**. That is 150 of 1,034 and 79 of 846 queries respectively, with **no drift signal**. For *orphan* and *new value*, some result changes may be legitimate data updates. They are reported, but not counted as errors. For DDL, the failures are *loud*: up to 48% of cached queries error out after a table rename (465 of 972).

**Cost (summed over the DBs):** a structural drift check takes 0.16–0.23 s in total (about 10 ms per DB). A full re-exploration takes about 1.0–1.2 s in total. `apply_schema_changes` (incremental) takes 1.3–1.9 s, which is **not cheaper than full re-exploration on Spider-sized DBs**. On small DBs the incremental path has no cost advantage. Whether it helps on large DBs is checked on BIRD below.

### 4.6 How coarse can invalidation afford to be? (dependency granularity)

Script: `research/experiments/dependency_granularity.py`. It parses all gold SQL with sqlglot (0 parse failures), extracts table and column dependencies, and simulates "column X changed" for every column that at least one query uses.

| Dev set | Queries | Column changes simulated | Avg share of cache hit, **column-level** | Avg share hit, **table-level** | Over-invalidation factor (mean / median) |
|---|---|---|---|---|---|
| Spider | 1034 | 334 | 16.4% | 44.2% | 5.44 / 2.90 |
| BIRD | 1534 | 606 | 8.7% | 41.7% | 18.85 / 6.54 |

So a policy that invalidates every answer touching a changed table, which is ARGUS's current granularity for hypotheses, discards several times more cached work than dependency-tracked invalidation. This is the classic view and plan-cache argument, measured here on Text-to-SQL caches.

### 4.7 Drift → staleness on BIRD dev (PARTIAL: 3 of 11 DBs finished when this was written)
DBs: california_schools, card_games, codebase_community. Raw output: `results/drift_bird_dev.log`. **The run stopped on the 4th DB with `OSError: No space left on device`.** The script kept all per-case DB copies (12 GB) until the end. This is now fixed, and each copy is deleted right after use. `drift_bird_dev.json` is empty, so these numbers come from the per-case log lines. To finish BIRD, re-run the command in §4.5 with `--root data/bird/dev_20240627 --kind bird` and keep at least 5 GB free. Same method as §4.5.

| Mutation | DB runs | Detected | Truly invalid | Marked stale | Missed | Over-invalidated | Cached SQL: errors after / changed / same |
|---|---|---|---|---|---|---|---|
| none (control) | 3 | 0 | 0 | 0 | 0 | 0 | 1 / 0 / 462 (*1 error = a slow query hitting the 10 s timeout, a harness artefact*) |
| rename FK child column | 3 | 3 | 4 | 34 | 0 | **30** | 66 / 0 / 397 |
| rename parent table | 2 | 2 | 46 | 46 | 0 | 0 | 219 / 0 / 60 |
| drop non-key column | 3 | 3 | 0 | 49 | 0 | **49** | 3 / 0 / 461 |
| re-code category *(data)* | 2 | 0 | 2 | 0 | 2 | 0 | 0 / **7** / 272 |
| rescale numeric *(data)* | 2 | 0 | 0 | 0 | 0 | 0 | 0 / **9** / 270 |
| new value *(data)* | 2 | 0 | 2 | 0 | 2 | 0 | 0 / 4 / 275 |
| orphan children *(data)* | 1 | 0 | 0 | 0 | 0 | 0 | 0 / 20 / 170 |

The pattern is the same as on Spider. Over-invalidation is larger on BIRD because its tables are wider: dropping one non-key column marked 49 hypotheses stale when **none** were actually wrong. Data-level changes produce no signal. Treat these numbers as preliminary.

---

## 5. Technical assets a paper can build on

| Asset | Where | Maturity | Why it matters for a paper |
|---|---|---|---|
| Evidence-scored FK inference with a coincidence correction (domain density) and distinguishing-token naming | `explorer.py::_score`, `integer_density`, `inclusion_evidence_factor`; `naming.py` | Working, tested, deterministic, explainable | Provides *per-join evidence vectors* (inclusion, density, name similarity, uniqueness, sampled?). That is the raw material for evidence-aware abstention or confidence. |
| Hypothesis store with lifecycle (proposed / confirmed / refuted / stale), evidence and counts | `memory.py` | Working, but **not wired back** into retrieval | Natural substrate for "knowledge with provenance". The missing wiring is cheap to add and is itself an experimental condition. |
| Structural drift detector with per-table fingerprints and column-level diff | `drift.py` | Working on SQLite. Postgres is code plus tests, not run here. | Baseline "DDL-only" detector to compare against. |
| PostgreSQL event-trigger → `pg_notify` → listener → incremental refresh | `sql/postgres_drift_triggers.sql`, `drift_listener.py`, `apply_schema_changes`, `Explorer.refresh` | Implemented and tested in CI only with a PG URL | An "online" setting (push, not poll) that most papers don't have. Also a latency and cost axis. |
| Incremental re-exploration (`Explorer.refresh`) | `explorer.py` | Implemented | The cost baseline for "repair only what depends on the change". |
| Per-node decision trace + LLM-returned join_path / assumptions | `orchestrator.py` | Working | Basis for explanation and user-study angles, and for dependency extraction (which beliefs an answer used). |
| Read-only enforcement at three layers | `db.py` | Working, tested | Production credibility. Not a research contribution on its own. |
| Blind-mode discovery benchmark harness | `benchmarks/evaluate.py` | Working | Turns any Spider/BIRD DB into an undocumented DB with ground truth. |
| Mutation and staleness harness (new, from this audit) | `research/experiments/drift_staleness.py` | New, working | Seed for an "evolving undocumented DB" benchmark generator. |

## 6. Gaps in ARGUS itself (engineering, not research)
1. Wire hypothesis status and confidence into `SchemaGraph`/`SchemaRetriever` (drop REFUTED/STALE edges, use the current confidence).
2. Make the per-question SQLite path use `apply_schema_changes` (incremental) instead of a full `explore()`.
3. Column-level invalidation (subjects already encode the column).
4. Record each answer's dependencies (tables, columns, joins, literals) in `query_log` so a change can be mapped to affected answers. This is the "query impact" feature the slides promise.
5. Separate "executed" from "correct" in `reflect`. Today success = no error.
