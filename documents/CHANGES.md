# ARGUS — fixes for FINDINGS.md §5, plus audit fixes

This is the project with every section-5 finding addressed (developed in a
separate `ARGUS_v2` copy, now the main code; the old code is in `deprecated/`).

All numbers below come from runs on this machine, old code vs new code, with
no LLM or API calls (relationship discovery is fully deterministic).

## Headline results

Blind relationship discovery (declared keys hidden, scored undirected against
the keys each database declares), with the project's own `argus bench discovery`:

| Benchmark | DBs | Old P / R / F1 | New P / R / F1 | FP | FN |
|---|---|---|---|---|---|
| Spider train+dev | 166 | 0.869 / 0.763 / 0.812 | **0.871** / 0.763 / **0.814** | 92 → 90 | 189 → 189 |
| Spider test (all) | 206 | 0.872 / 0.783 / 0.825 | **0.874** / 0.783 / **0.826** | 109 → 107 | 205 → 205 |
| Spider test, 40 DBs unseen in train/dev | 40 | 0.886 / 0.892 / 0.889 | 0.886 / 0.892 / 0.889 | 17 → 17 | 16 → 16 |
| BIRD dev | 11 | 0.705 / 0.644 / 0.673 | **0.728** / 0.644 / **0.684** | 28 → 25 | 37 → 37 |

Local suite (`bench/accuracy_suite.py`): BIRD dev as SQLite *and* as the
key-less PostgreSQL copies, chinook, sakila, their `no_keys` copies, olist
(SQLite + PostgreSQL), plus two messy databases downloaded for this work
(Northwind with 17 views; Pagila for PostgreSQL with 7 views and 36 range
partitions):

| Database | Old FP | New FP | FN change |
|---|---|---|---|
| sakila / no_keys_sakila (SQLite) | 15 / 15 | **5 / 5** | none |
| Northwind (SQLite) | 38 | **1** | none |
| Pagila (PostgreSQL), base tables only | 18 (+208 on partitions) | **5** | none |
| card_games, european_football_2 (SQLite) | 8, 5 | 7, 3 | none |
| everything else | — | identical | none |

No true positive was lost anywhere. Every run is now reproducible: two
back-to-back runs give byte-identical snapshots on every database, PostgreSQL
included (the old code differed run to run on 5 of 28).

## What changed, by finding

### 5.1 Composite foreign keys — implemented, **off by default**
`Explorer._infer_composite` (enable with `ARGUS_COMPOSITE_FKS=1`). Parents are
declared multi-column PKs/unique constraints (2–4 columns, minimal); children
must name every key column exactly; distinct child tuples are tested for
inclusion, hash-sampled. Two precision guards: peer tables sharing the same key
with mutual inclusion are not linked, and only the widest key matched per child
is reported (no transitive edges).

Measured: Spider +21 TP / +16 FP (F1 0.814 → 0.821, precision 0.871 → 0.856);
BIRD +3 FP (formula_1 `pitStops → lapTimes`, a real but undeclared inclusion);
held-out Spider test unchanged (no composite keys there). Because precision drops
on both benchmarks and no held-out split contains composite keys to tune on, it
stays opt-in, as FINDINGS §6 recommends.

### 5.2 Vector rescue
`_hash_embed` now uses a BLAKE2b digest instead of salted `hash()`: identical
vectors across processes (test spawns 3 processes with different
`PYTHONHASHSEED`). Retrieval benchmark (`bench/retrieval_suite.py`, all 1,534
BIRD dev questions, gold tables from gold SQL): table recall 0.9778 for stable
hash, salted hash (two seeds), and rescue disabled alike — the layer added
**zero** tables. README and docstring no longer claim synonym matching.

### 5.3 Sampled-parent density / 5.4 sampled uniqueness
`Explorer._exact_parent_stats`: every parent candidate of a sampled table is
re-measured over the whole table (COUNT, COUNT DISTINCT unless declared unique,
MIN, MAX) — one query per table. Non-unique columns are rejected; density uses
exact figures (e.g. BIRD `trans.trans_id`: sampled range 1–323,278 vs true
1–3,682,987). Falls back to sampled figures on timeout.

### 5.5 In-database vs in-memory normalisation
New `argus/values.py`. SQLite registers `normalize_value` itself as a SQL
function (with a fast pure-SQL path for values where the result provably
matches — fuzzed on 6,050 values, 0 mismatches); PostgreSQL gets an equivalent
SQL expression (matches Python on ASCII text and numbers; documented locale
differences). The DB check compares raw first and re-measures normalised only
when that could change the answer. Verified: zero-padded codes vs integers, and
mixed case, were found by the old in-memory path but **missed** by the old
in-database path; both paths now agree. Also fixed: long numeric codes
(≥ 1e15) were rounded through float and could collide; integral values are now
exact.

### 5.6 Belief lifecycle
`argus/agents/sql_usage.py` parses the SQL (sqlglot scopes): ON/WHERE
equalities, USING, IN-subqueries, correlated subqueries. Only relationships the
SQL actually joins on are confirmed; refutation targets only joined
relationships using the column the error names. `upsert_hypothesis` now keeps
execution history across re-exploration (fresh confidence +0.02 per
confirmation −0.15 per refutation, learned status kept; stale beliefs
re-derived fresh; catalog beliefs authoritative). Answer confidence uses the
same joined-relationship logic.

### 5.7 Reproducible sampling
Partial samples are drawn in a fixed pseudo-random order (MD5 of the value):
deterministic and unbiased. (Ordering by value was tried first: it made samples
deterministic but biased toward low values and *added* false positives such as
`Player.player_api_id → Player_Attributes.id`.) Complete samples keep the fast
unordered query. PostgreSQL profiling queries disable synchronized scans and
parallel workers. Timeouts fall back to scan order.

### 5.8 Documentation / configuration
All score weights, density breakpoints and penalties are settings
(`ARGUS_WEIGHT_*`, `ARGUS_DENSE_*`, `ARGUS_SEMIDENSE_*`, `ARGUS_PENALTY_*`) with
the calibrated defaults. Added the `.env.example` the README referred to (no
secrets). README: no hard-coded test count, corrected vector/memory/limitation
claims, real Spider/BIRD numbers.

## Audit fixes (found while testing)

* **Views** were treated as tables in inference: every copied column looked
  like a perfect foreign key (Northwind 35+ FPs, Sakila 10). Views are still
  profiled and retrievable but excluded from inference (`TableProfile.is_view`).
* **PostgreSQL partitions** were listed as separate tables (Pagila: 208 FPs,
  and dozens of duplicate tables in the LLM context). They are now folded into
  their parent in both exploration and drift detection.
* **PostgreSQL MIN/MAX on uuid/boolean** failed the whole profiling batch
  (pre-existing; e.g. every musicbrainz table with a `gid`), silently dropping to
  slow per-column profiling without min/max. Extrema are now only requested
  where supported.
* **Statistical screen** (`Explorer._implausible`) skips in-database checks the
  parent's random sample already rules out (false-rejection bound < 1e-6);
  verified to change no result on any benchmark.

## Cost

Deterministic sampling reads every distinct value of a column that does not fit
in the sample. BIRD dev exploration: 57 s → 63 s; Spider: 11 s → 11 s. Very
large PostgreSQL databases pay more: musicbrainz (1.8 GB, 372 tables, 30 s query
timeout) went from 129 s to 420 s, finding exactly the same 258 relationships.
Exploration runs once per database; results are kept in memory.

## Tests

`tests/test_findings.py` adds regression tests for every finding and audit fix.
One existing test was updated for the intended 5.6 behaviour change
(`test_schema_errors_refute_but_syntax_errors_do_not`). 252 passed, plus the 17
live-drift tests against PostgreSQL (`ARGUS_TEST_PG_URL` set).

## Files

* `bench/accuracy_suite.py`, `bench/retrieval_suite.py` — the measurement harnesses.
* Downloaded data (new folders only): `D:\databases\downloaded\spider`,
  `...\spider_zip` (archive), `...\northwind`, `...\pagila`; PostgreSQL database
  `pagila_dl` was created. Nothing existing was modified or deleted.
