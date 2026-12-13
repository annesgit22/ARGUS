5. Accuracy findings — where FP/FN risk actually lives

These are separate from the safe optimisations above.

5.1 Composite foreign keys are structurally undiscoverable

_parent_candidates (explorer.py:904-930) only accepts single-column unique parents: a single PK or a single-column declared-unique constraint, or a measured one-distinct-per-row column. Spider's ground truth is full of composite keys, and the evaluator scores each column pair:

- college_2: section(course_id, sec_id, semester, year) referenced by takes and teaches — 8 of its 12 misses; plus composite classroom(building, room_number).
- sakila_1: staff.staff_id <-> store.manager_staff_id is single, but several others are data/domain issues.
- baseball_1: 18 misses, mostly single-column player_id/team_id edges, which suggests the sample-era algorithm was more restrictive than current code, or the data has heavy orphan rates. The report predates the current explorer, so rerun before diagnosing.

The fix is bounded because the composite parent sets are already collected in table.unique_constraints. For each declared multi-column unique/PK, test tuple inclusion of a child column set against the parent set. The hard part is candidate generation without combinatorial blow-up and keeping precision: require name agreement and co-occurrence, and emit the same column-pair edges the evaluator expects. This is the single biggest recall lever available.

5.2 The vector rescue is not semantic and is not deterministic

Two independent problems in vector_index.py:

1. _hash_embed uses Python's hash(token) (vector_index.py:47), which is salted per process. Verified: the same tokens produce different vectors in separate runs, contradicting the module docstring's "identical on every machine and every run." This affects which tables vector rescue adds and makes benchmark runs non-reproducible.
2. A hashing bag of tokens cannot match synonyms. I measured: ["customer","order","total"] scores 0.802 on the orders document (barely over the 0.8 rescue threshold); ["buyer","purchase"] scores exactly 0.5 (cosine 0) on every table; ["client","region"] scores 0.641. The layer only fires when lexical tokens already overlap, which BM25 has already found. The README claim that it "catches a question phrased entirely in synonyms" is not true of this implementation.

It is additive and harmless today, but do not spend optimisation effort on it. Either replace the embedding with a real offline model (fastembed/sentence-transformers) or lower the threshold — the latter only adds token-overlap noise and should be validated. Replacing hash() with a stable digest (e.g. blake2b(token.encode()).digest()) is a strict correctness fix, though it may change which tables rescue adds relative to a given previous run.

5.3 Sampled-parent density can under-discount coincidence

_parent_density (explorer.py:970-986) estimates density for a non-exhaustive parent as distinct_count / (max - min + 1) from the profile. When a large dense integer key is sampled, the sample may span the whole range while distinct_count is only the sample size, so density is grossly underestimated (e.g. 200k distinct over a 10M span → 0.02 instead of ~1.0). The coincidence discount then does not apply, and unrelated integer columns can look like foreign keys. For parents that are declared unique/PK, row_count / span is the exact full-table density and should be used instead. This is a precision fix, but it will lower scores on some large-key edges, so measure recall before shipping.

5.4 Sampled uniqueness can create false parents

_parent_candidates accepts a parent if distinct_count == row_count - null_count on the sample for tables above the 200k scan limit. A column that is unique in the first 200k rows but repeats later is accepted as a parent. This is an acknowledged trade-off in the docstring, but it is a real false-positive source on large tables. A bounded verification — one COUNT(*) vs COUNT(DISTINCT) per candidate parent on sampled tables — costs one query per parent and closes it. That is a precision/CPU trade-off worth benchmarking.

5.5 _db_inclusion and the Python normaliser disagree

The in-memory path compares normalize_value output: "007", 7, and 7.0 all become "7", and text is casefolded (explorer.py:100-132). The in-database path (explorer.py:988-1026) compares raw SQL values, casting both sides to TEXT when the type families differ. "007" in a text column will not match 7 in an integer column, and case differences do not match. So the same pair can pass when the parent fits in memory and fail when it requires a DB check. This is a consistency bug that likely costs recall. Fixing it needs a dialect-specific normalised SQL expression, or fetching and comparing in Python for small domains; it will change discovery results, so benchmark it.

5.6 Belief lifecycle can entrench false positives

_subjects_for (orchestrator.py:663-680) confirms every relationship between every table the LLM claimed to use, not the joins actually written. A successful query that merely retrieves orders and customers confirms all edges between them, including unused false ones. Since upsert_hypothesis never lowers a CONFIRMED belief (memory.py:299-309), re-exploration cannot correct it. Conversely, a single refutation decays confidence by 0.15 but the next exploration restores it to the freshly inferred value (or the confirmed maximum). Narrowing confirmation to join columns actually present in the SQL — sqlglot can give you the ON predicates — would make the learning loop do what the README says it does. This is a quality fix, not a speed fix.

5.7 Sampling is not guaranteed reproducible

SELECT DISTINCT ... LIMIT n with no ORDER BY is plan- and layout-dependent. It is stable on a quiescent SQLite file and usually on PostgreSQL, but nothing guarantees it, and after vacuum/parallel scans it can change. That contradicts the "fully reproducible" claim and adds run-to-run variance to FP/FN. Options: deterministic ordering by a stable expression, PostgreSQL TABLESAMPLE ... REPEATABLE, or SQLite rowid-stride sampling. All change results; measure.

5.8 Documentation drift

- README says "187 tests"; the suite has 205 passing.
- README says "Every threshold in this pipeline is configurable through .env". The thresholds (min_inclusion, min_fk_confidence, min_child_distinct, sample sizes) are; the score weights and penalties are hardcoded at explorer.py:778-813 (0.45/0.42/0.08/0.05, density breakpoints 0.85/0.5, penalties 0.45/0.6/0.95/0.9/0.7). If tuning is planned, expose them.

---

6. Recommended sequence

Phase 1 — zero-risk, verify output equality
1. db.py: remove redundant per-query BEGIN READ ONLY; set statement_timeout once per connection, override only when different.
2. explorer.py + drift.py: one Inspector, get_multi_* reflection, shared unique-constraint helper.
3. memory.py: one transaction for record_snapshot_hypotheses.
4. drift.py: SQLite PRAGMA schema_version fast path.
5. generator.py: enforce_read_only=False after the first parse; repeat-SQL short-circuit.

Expected: PG exploration 2–3× faster; SQLite per-question drift nearly free; memory writes >50× faster. No change to any inferred relationship or fingerprint, verified by golden snapshots.

Phase 2 — CPU and throughput
6. Explorer: precompute name token sets, parent token index.
7. Retriever: precompute BM25 counters; graph: cache join paths.
8. Orchestrator: narrow the lock scope around the LLM call.
9. Stable vector hashing (correctness/reproducibility, then re-baseline retrieval).

Phase 3 — accuracy, benchmark-gated
10. Rerun python -m argus bench discovery on Spider and BIRD with the current code; the on-disk report is stale and the PG copies here have no declared FKs to score.
11. Fix _db_inclusion normalisation; add fixtures for zero-padded codes and mixed case.
12. Fix sampled-parent density for declared-unique integer parents.
13. Narrow mark_confirmed to actual join predicates.
14. Composite-FK inference behind a flag, scored on a held-out benchmark split.
15. Tune weights/thresholds only on a train split, report on holdout. Do not tune against the same 166 databases the README quotes.

Verification protocol: capture full snapshots (tables, columns, stats, relationships, fingerprints) for the Spider fixtures and the local BIRD PG databases before each refactor, and assert deep equality after. Without that, "output-identical" is an assertion, not a measured fact. The Spider ground truth also understates precision: bike_1's station.id <-> trip.start_station_id is a genuine relationship scored as a false positive because Spider did not declare it.

---

7. What I would not dogate and the child-domain prune both rely on exact counts; approximation converts a known-good precision guard into a false-positive source.
- Lower full_scan_row_limit or swap in TABLESAMPLE for profiling without a benchmark. It changes distinct_count, which decides parent candidacy, density, and the domain-size prune — all three feed FP/FN directly.
- Lower min_inclusion to chase recall. With precision at 0.88 and recall at 0.74 on Spider, the misses are largely structural (composite keys, non-unique targets), not threshold-limited. Loosening inclusion buys recall with false relationships.
- Parallelise profiling on SQLite. The read-only engine uses check_same_thread=False, but concurrent scans fight over page cache and can observe different database states; the gain is not worth the consistency risk.
- Change the score weights without a held-out split. The current numbers look calibrated; unvalidated changes are how precision quietly degrades.

---

8. Measurement gaps

- No Spider/BIRD SQLite data is present in the repo, only the JSON reports, so I could not rerun discovery. The local PostgreSQL BIRD copies have zero declared FKs (declared: 0 on all three I explored), so they are usable for timing but not for precision/recall.
- The Spider report is three months older than the current explorer; treat its per-database details as historical.
- I did not benchmark the web layer or multi-user concurrency; the lock finding is from code inspection.