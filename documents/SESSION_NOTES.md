# ARGUS — session notes (2026-12-12 / 13)

A complete record of the work done in this session: what was asked, what was
changed, what was measured, what was found along the way, and what is left
for you to decide. `CHANGES.md` (same folder) is the shorter, technical
change log; this file is the full story.

---

## 1. The brief

* Fix every item in section 5 ("Accuracy findings", 5.1–5.8) of `FINDINGS.md`
  without noticeably worsening false negatives or false positives.
* Test on the databases in `D:\databases` and on PostgreSQL (`D:\postgres`).
* Afterwards audit the code again, fixing new problems where worthwhile.
* Work in a **new folder**, leaving the existing codebase untouched.
* **Delete nothing**; deletions are left for you to approve.
* Later additions: the existing tests are outdated, so don't rely on them;
  you may download new messy databases; run a deterministic (no API)
  benchmark on BIRD and Spider for both the old and the new system.

## 2. Where things are

> **Layout changed on 2026-12-13 (see section 11).** The fixed code, first
> built in `D:\ARGUS\ARGUS_v2`, now lives at the project root `D:\ARGUS`.
> The old code is in `D:\ARGUS\deprecated`, and all documents are in
> `D:\ARGUS\documents`. Paths below are the current ones.

| What | Location |
|---|---|
| New code (all fixes) | `D:\ARGUS` (`argus/`, `tests/`, `bench/`, …) |
| Original code | `D:\ARGUS\deprecated` |
| Technical change log | `documents\CHANGES.md` |
| This file | `documents\SESSION_NOTES.md` |
| Benchmark harnesses | `bench\accuracy_suite.py`, `bench\retrieval_suite.py` |
| New regression tests | `tests\test_findings.py` |
| Spider (downloaded) | `D:\databases\downloaded\spider\spider_data` (archive in `...\spider_zip`) |
| Northwind (downloaded) | `D:\databases\downloaded\northwind` |
| Pagila (downloaded) | `D:\databases\downloaded\pagila`, loaded into PostgreSQL as database `pagila_dl` |

During the fix work the original code was left untouched. The deleted
`demo/` files and the untracked `.old/` folder were already there before this
session; `.old/` is now `deprecated\demo`.

## 3. Results: old system vs new system

All numbers come from runs on this machine with **no LLM or API calls**.
Relationship discovery is fully deterministic. Method: the project's own
`argus bench discovery` hides the declared keys, lets ARGUS infer
relationships blind, then scores the result (undirected) against the keys each
database declares.

| Benchmark | DBs | Old P / R / F1 | New P / R / F1 | FP | FN |
|---|---|---|---|---|---|
| Spider train+dev | 166 | 0.869 / 0.763 / 0.812 | **0.871** / 0.763 / **0.814** | 92 → 90 | 189 → 189 |
| Spider test (all) | 206 | 0.872 / 0.783 / 0.825 | **0.874** / 0.783 / **0.826** | 109 → 107 | 205 → 205 |
| Spider test, 40 DBs not in train/dev (held out) | 40 | 0.886 / 0.892 / 0.889 | 0.886 / 0.892 / 0.889 | 17 → 17 | 16 → 16 |
| BIRD dev | 11 | 0.705 / 0.644 / 0.673 | **0.728** / 0.644 / **0.684** | 28 → 25 | 37 → 37 |

Local suite (`bench/accuracy_suite.py`) covered BIRD dev as SQLite and as the
key-less PostgreSQL copies, chinook, sakila, their `no_keys` copies, olist
(SQLite and PostgreSQL), and the two downloaded messy databases:

| Database | Old FP | New FP | FN change |
|---|---|---|---|
| sakila / no_keys_sakila (SQLite) | 15 / 15 | **5 / 5** | none |
| Northwind (SQLite, 17 views) | 38 | **1** | none |
| Pagila (PostgreSQL, 7 views, 36 partitions) | 18 (+208 on partitions) | **5** | none |
| card_games, european_football_2 | 8, 5 | 7, 3 | none |
| everything else | — | identical | none |

* **No true positive was lost on any database.**
* **Reproducibility:** two back-to-back runs now give byte-identical snapshots
  on every database, PostgreSQL included. The old code gave different results
  between runs on 5 of 28 databases.
* **Tests:** 254 passed (252 plus the PostgreSQL live-drift tests with
  `ARGUS_TEST_PG_URL` set). One existing test was updated for the intended
  behaviour change in 5.6.

### Cost

| Database | Old exploration time | New exploration time |
|---|---|---|
| BIRD dev | 57 s | 63 s |
| Spider | 11 s | 11 s |
| musicbrainz (PostgreSQL, 1.8 GB, 372 tables) | 129 s | 420 s, same 258 relationships |

The slowdown is what deterministic sampling costs. It is paid once per
database, because results are kept in memory.

## 4. Section 5 findings: what was done

### 5.1 Composite foreign keys could not be discovered
* **Done:** implemented `Explorer._infer_composite` (in `_composite_keys`,
  `_tuple_inclusion`, `_measure_composite`).
  * Parents are declared multi-column PKs or unique constraints (2–4 columns,
    minimal).
  * The child must name every key column exactly.
  * Distinct child tuples are tested for inclusion, hash-sampled.
  * Guards: peer tables that share a key with mutual inclusion are not
    linked, and only the widest matched key per child is reported.
* **Measured:** Spider +21 TP / +16 FP (F1 0.814 → 0.821, but precision
  0.871 → 0.856). BIRD +3 FP (formula_1 `pitStops → lapTimes`, a real but
  undeclared inclusion). Held-out Spider unchanged.
* **Decision:** **off by default**, enable with `ARGUS_COMPOSITE_FKS=1`.
  Precision falls on both benchmarks, and there is no held-out data with
  composite keys to tune on.

### 5.2 Vector rescue was neither semantic nor deterministic
* **Done:** replaced Python's salted `hash()` with BLAKE2b
  (`vector_index._token_digest`), so vectors are identical across processes.
* **Measured** with `bench/retrieval_suite.py` on all 1,534 BIRD dev
  questions (gold tables taken from the gold SQL): table recall is 0.9778
  with the stable hash, the salted hash (two seeds) and rescue disabled
  alike. **The layer added zero tables.**
* README and docstring no longer claim synonym matching.

### 5.3 Sampled-parent density under-discounted coincidence / 5.4 Sampled uniqueness created false parents
* **Done:** `Explorer._exact_parent_stats` re-measures every parent candidate
  of a sampled table (more than 200k rows) over the whole table, with one
  query per table: COUNT, COUNT DISTINCT (unless declared unique), MIN and MAX.
  * Columns that are not really unique are rejected.
  * Density uses exact figures. Example: BIRD `trans.trans_id` has a sampled
    range of 1–323,278 against a true range of 1–3,682,987.
  * Falls back to the sampled figures on timeout.

### 5.5 The in-database check and the Python normaliser disagreed
* **Done:** new module `argus/values.py`.
  * SQLite registers `normalize_value` as a SQL function (`argus_norm`), with
    a fast pure-SQL path where the result is provably the same. Fuzzed on
    6,050 values: 0 mismatches.
  * PostgreSQL gets an equivalent SQL expression (regex plus `trim_scale`).
    It matches Python on ASCII text and numbers; locale differences are
    documented.
  * The DB check compares raw values first and re-checks normalised values
    only when that could change the answer.
* **Verified bug:** zero-padded codes against integers, and mixed case, were
  found by the old in-memory path but **missed** by the old in-database path.
  Both paths now agree.
* **Also fixed:** numeric codes of 1e15 or more were rounded through float and
  could collide. Integral values are now exact (Decimal); numbers with
  exponent >100 are treated as text.

### 5.6 The belief lifecycle could entrench false positives
* **Done:** new `argus/agents/sql_usage.py` parses the generated SQL with
  sqlglot scopes. It handles ON/WHERE equalities, USING, IN-subqueries and
  correlated subqueries.
  * Only relationships the SQL actually joins on are confirmed.
  * Refutation targets only joined relationships that use the column named in
    the error.
  * `upsert_hypothesis` keeps execution history across re-exploration: fresh
    confidence +0.02 per confirmation and −0.15 per refutation, and the
    learned status is kept.
  * Stale beliefs are re-derived fresh; catalog-declared facts stay
    authoritative.
  * Answer confidence in `orchestrator.py` uses the same joined-relationship
    logic.

### 5.7 Sampling was not guaranteed reproducible
* **Done:** partial samples are drawn in a fixed pseudo-random order (MD5 of
  the value), which is deterministic and unbiased.
  * Complete samples keep the fast unordered query.
  * PostgreSQL profiling runs with `synchronize_seqscans=off` and no parallel
    workers.
  * If hash ordering times out, it falls back to scan order, and the
    in-database check then matches that same sample (`fell_back` logic).
* **Lesson:** ordering by value was tried first. It was deterministic but
  biased toward low values, and it **added** false positives such as
  `Player.player_api_id → Player_Attributes.id`, so it was replaced.

### 5.8 Documentation and configuration drift
* All score weights, density breakpoints and penalties are now settings
  (`ARGUS_WEIGHT_*`, `ARGUS_DENSE_*`, `ARGUS_SEMIDENSE_*`, `ARGUS_PENALTY_*`)
  with the calibrated defaults.
* Added the `.env.example` the README referred to (no secrets).
* README: removed the hard-coded test count, corrected the vector, memory and
  limitation claims, and added the real Spider/BIRD numbers and cost figures.

## 5. Extra problems found during the audit (all fixed)

| Problem | Effect | Fix |
|---|---|---|
| **Views treated as tables** in relationship inference | Every column a view copies looks like a perfect FK: Northwind 35+ FPs, Sakila 10 | `TableProfile.is_view`. Views are still profiled and retrievable but excluded from inference |
| **PostgreSQL partitions listed as separate tables** | Pagila: 208 FPs and dozens of duplicate tables in the LLM context | Folded into their parent table in both exploration and drift detection |
| **PostgreSQL MIN/MAX on uuid/boolean** failed the whole profiling batch (also in the original code) | Every musicbrainz table with a `gid` silently dropped to slow per-column profiling with no min/max | `_wants_extrema` only requests extrema for ordered types |
| Expensive in-database checks that could not succeed | Slow exploration on big databases | `Explorer._implausible`: a statistical screen using the parent's random sample skips checks it already rules out (false-rejection bound < 1e-6). Changed no benchmark result |

## 6. Problems hit while working

* Ordering samples by value added FPs, so it was replaced with hash ordering
  (see 5.7).
* The Python UDF was slow for SQLite normalisation, so a C-level SQL fast
  path was added and fuzz-verified.
* The extra normalisation checks made musicbrainz time out. Fixed with the
  canonical-value shortcut, the statistical screen and the scan-order
  fallback.
* The first fallback version brought back the `cardKingdomId` and
  `player_api_id` FPs. Fixed with the `fell_back` rule, and a test now covers
  it.

## 7. Q&A from this session: "tables in context" and "Schema retrieved"

**Question:** why is there an option for "tables in context", and why does
"Schema retrieved" show almost every table?

**Answer:** "tables in context" (UI default 8) is the **maximum number of
tables whose schema is sent to the LLM** with the question. The retriever
(`argus/agents/retriever.py`, `retrieve()`) treats it as a budget to fill, not
a rarely reached ceiling:

1. **Seeds** (highlighted pills): tables whose names and columns match the
   question. Scores are scaled against the best match, so any table scoring at
   least 25% of the top one becomes a seed. That threshold is loose.
2. **Bridges:** tables needed to join the seeds together.
3. **One-hop expansion:** neighbours along relationships with at least 0.6
   confidence, strongest first, **added until the cap is reached**.
4. **Vector rescue:** fills any remaining slots. In practice it adds nothing
   (see 5.2).

Most test databases have about 5–15 tables, so 8 is often half the schema or
all of it.

**Why it's built this way:** a missing table makes correct SQL impossible,
while an extra table only costs prompt tokens. Recall is high: the gold
tables were in the context 97.8% of the time across 1,534 BIRD questions.
Precision is low.

* Lower the setting (3–4) for tighter, cheaper prompts, at higher risk of
  omission.
* Raise it for big schemas (for example musicbrainz, 372 tables).

**Possible improvement (not done yet):** only expand when the seeds can't be
joined on their own, or cap expansion at seeds + 2. Measure the recall cost
first with `bench/retrieval_suite.py` (no API calls).

## 8. How to re-run the measurements

```
# relationship discovery, old vs new
python bench\accuracy_suite.py --code-root D:\ARGUS\deprecated --out old.json
python bench\accuracy_suite.py --code-root D:\ARGUS --out new.json
#   optional: --only <db...>  --skip <db...>  --env KEY=VALUE (e.g. ARGUS_COMPOSITE_FKS=1)

# Spider / BIRD discovery benchmark (run from D:\ARGUS for new, D:\ARGUS\deprecated for old)
python -m argus bench discovery <root-with-databases>

# retrieval recall on BIRD dev questions
python bench\retrieval_suite.py --code-root D:\ARGUS --out retrieval.json
#   --variant default|none|salted   --max-tables 8

# tests (set ARGUS_TEST_PG_URL to include the live PostgreSQL drift tests)
python -m pytest        # pytest.ini limits collection to tests/
```

Held-out set: the 40 databases in Spider's `test_database` that are not in
`database/`.

## 9. Waiting for your decision (nothing has been deleted)

* `D:\databases\downloaded\spider_zip`: the Spider archive, no longer needed
  after extraction.
* PostgreSQL database `pagila_dl`, created for testing.
* `D:\ARGUS\.argus`: runtime state from the new code's test runs (the
  old runtime state is in `deprecated\.argus`).
* Scratch files in the session scratchpad (temporary patch and benchmark
  scripts).
* Whether to turn on composite FKs.
* `deprecated\` as a whole, once you no longer need the old code.

## 10. Data sources

* Spider: community re-host [HAL-9001/spider-databases](https://huggingface.co/datasets/HAL-9001/spider-databases)
  (not the official Yale archive; SHA-256 starts `00636695`); original
  project [taoyds/spider](https://github.com/taoyds/spider).
* Northwind: github.com/jpwhite3/northwind-SQLite3
* Pagila: github.com/devrimgunduz/pagila

## 11. Cleanup (2026-12-13)

At your request the project was reorganised. Nothing was deleted except the
emptied `ARGUS_v2` folder.

| Moved | From | To |
|---|---|---|
| Old code: `argus/`, `tests/`, `reports/`, `run.py`, `requirements.txt`, `README.md` | `D:\ARGUS` | `deprecated\` |
| Old demo (was the untracked `.old/`) | `.old\` | `deprecated\demo\` |
| Old runtime memory | `.argus\` | `deprecated\.argus\` |
| New code: `argus/`, `tests/`, `bench/`, `reports/`, `run.py`, `requirements.txt`, `.env.example`, `.argus/` | `ARGUS_v2\` | `D:\ARGUS` |
| `CHANGES.md`, `SESSION_NOTES.md`, `FINDINGS.md` | root / `ARGUS_v2` | `documents\` |
| `README.md` (new) | `ARGUS_v2\` | `D:\ARGUS` (repo root, so GitHub shows it) |
| `design_presentation.pdf`, `design_v2_bw.pptx`, `old_presentation\` | `D:\ARGUS` | `documents\` |

* `ARGUS_v2`'s copies of `FINDINGS.md`, `.env`, `.gitignore` and
  `.gitattributes` were byte-identical to the root ones, so only one of each
  was kept.
* Added `pytest.ini` (`testpaths = tests`) so a bare `pytest` does not also
  collect the old tests in `deprecated/`.
* Left in place: `.venv`, `.git`, `.claude`, `.pytest_cache`, `.DS_Store`.

## 12. Retrieval miss analysis and fixes (2026-12-13)

**Question:** would an embedding model help retrieval? Before deciding, every
BIRD dev question whose gold tables did not all reach the prompt was examined
(56 of 1,534). Scripts: `miss_analysis.py`, `retrieval_variants.py` (session
scratchpad); the committed harness is `bench/retrieval_suite.py`.

### Causes of the 56 misses

| Cause | ≈ Questions | Example | Embedding would help? |
|---|---|---|---|
| Expansion stopped after one hop | 18 | "superpowers of 3-D Man": `superpower` → `hero_power`, never `superhero`; only 2 of 8 slots used | No |
| BIRD evidence hint not used by retrieval (only by SQL generation) | ~25 (overlap) | "hometown" → `city`, "website" → `url`, "male" → `gender` | Partly, but the hint already gives the mapping |
| Person names not indexed (high-cardinality columns) | ~10 | "Lewis Hamilton" → `drivers` | No (value lookup, not meaning) |
| Budget full on a 13-table schema (formula_1) | ~8 | needed table ranked 9th–12th | No |
| True synonyms / other vocabulary | ~10–14 | "dumbest" → `Intelligence`, "withdrawals" → `'VYBER'` (Czech), "creatinine phosphokinase" → `CPK` | Some |

**Conclusion:** an embedding model could help at most ~1% of questions; it was
not added.

### Changes made
* `SchemaRetriever.retrieve()` takes `hint=` (scored together with the
  question; the context still records the original question) and defaults to
  `expansion_hops=2`.
* `Orchestrator` passes the question's hint (BIRD evidence) to retrieval as
  well as to generation.
* `bench/retrieval_suite.py` passes the evidence by default (`--no-evidence`,
  `--hops N` to override); it still runs against `deprecated/`.
* Tests: `TestRetrievalReach` in `tests/test_findings.py` (two-hop reach
  through a link table, hint scoring, orchestrator passes the hint).
  255 passed.

### Measured (no LLM): questions with every gold table in the prompt

| | BIRD dev | Spider dev |
|---|---|---|
| Old (1 hop, question only) | 1,478 / 1,534 (96.4%), 5.50 tables | 1,030 / 1,034 (99.6%), 3.57 tables |
| 2 hops | 1,496 (97.5%), +18 / −0 | 1,034 (100%), +4 / −0, 3.98 tables |
| 2 hops + evidence (**new default**) | **1,515 (98.8%)**, +45 / −8, 6.18 tables | n/a |

The 8 BIRD questions lost with evidence: mostly formula_1, where evidence
seeds more tables and a needed one falls past the 8-table cap; one is a BIRD
data error (a player-weight question paired with evidence about team names).
Vector rescue still added zero tables. These figures measure what reaches the
LLM, not final SQL accuracy; that needs the execution benchmark.
