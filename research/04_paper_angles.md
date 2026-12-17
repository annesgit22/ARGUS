# 04 — Recommended paper angles

There are two angles. **Angle 1 is the recommended main paper.** Angle 2 is a resource/benchmark paper that shares most of the work, and can either be part of Angle 1 or a separate submission.

---

## Angle 1 (recommended): keeping an agent's self-learned database knowledge true as the database changes

**Working title:** *"Stale Joins, Silent Answers: Dependency-Scoped Maintenance of Self-Inferred Knowledge for Text-to-SQL on Evolving, Undocumented Databases"*

**Contribution statement.** Text-to-SQL agents increasingly *learn* about a database: inferred joins, value domains, verified question→SQL pairs. Yet every published Text-to-SQL memory system is evaluated on a frozen database, and products invalidate this knowledge by hand, if at all. We show that this knowledge goes stale in two ways:
- **loudly**, through DDL: up to 48% of a DB's cached queries break after one table rename;
- **silently**, through data changes: 0/74 detected, and up to 15% of cached answers wrong with no error.

We also show that the natural fix, invalidating per table, throws away 3–6× more valid knowledge than needed. We propose a maintenance layer that:
1. keeps an **object→knowledge dependency index** over hypotheses and cached answers;
2. combines **push triggers** (PostgreSQL event trigger → `pg_notify`; SQLite fingerprints) with **statistical re-verification** of the hypotheses an answer relied on;
3. **repairs** renames and splits instead of discarding.

Contributions:
- **C1 (measurement):** the first quantification of staleness of *self-inferred* Text-to-SQL knowledge and cached answers under schema *and* data drift, on Spider/BIRD with hidden FKs (invalidation precision/recall, stale-answer rate).
- **C2 (method):** dependency-scoped, dual-trigger maintenance with rename/split repair, deterministic and LLM-free, plugged into an agent (ARGUS).
- **C3 (evaluation over time):** execution accuracy, stale-answer rate and maintenance cost along change timelines, against no-memory, static memory, full re-exploration, table-level invalidation, outcome-triggered invalidation (LCG-style) and verify-on-read (DCM-style) baselines.

**Why it's new** (from `03_gap_analysis.md`, G1/G2/G8):
- Text-to-SQL memory papers (MEM-SQL, SDAM, AgentSM, MIRA, LCG) are all static-DB.
- MEM-SQL, Cook et al. and SQL Query Engine name this as open.
- Invalidation Contracts and DCM are not Text-to-SQL, and each covers only one trigger type.
- Env-Probing uses an LLM curator with no change signal.
- No product invalidates verified queries automatically (Vanna #724, WrenAI #2702).
- **We do not claim the technique (plan-cache-style dependency tracking) as new.**

**What to build on top of the current code:**
1. **Close the loop.** Build `SchemaGraph` from memory, not the raw snapshot. Drop STALE and REFUTED edges and use the live confidence (`orchestrator._install`, `memory.hypotheses`).
2. **Dependency index.** Add a `dependencies(knowledge_id, kind, object)` table. Fill it for hypotheses (already encoded in `subject`) and for `query_log` (sqlglot extraction from `research/experiments/dependency_granularity.py::deps`).
3. **Column-level invalidation.** `DriftDetector.check` already diffs columns; pass columns, not tables, to a new `Memory.invalidate(objects)`.
4. **Statistical fingerprint and re-verification.** Per column, store distinct count, top-k values, min/max and null fraction. Per FK, store the inclusion coefficient. Re-check on a schedule or lazily before use. Mark entries "suspect", then STALE.
5. **Repair.** Detect renames (dropped and added column with the same type and value fingerprint) and rewrite hypotheses and cached SQL with sqlglot. Re-verify.
6. **Incremental path on SQLite.** Use `apply_schema_changes` in `_node_drift_check`.
7. **Honest confirmation.** Stop treating "executed" as "confirmed". Use result checks such as non-empty results and no join fan-out (G9).

**Experimental design:**
- **Datasets:**
  - Spider dev (20 DBs, 1,034 questions) and BIRD dev (11 DBs, 1,534 questions), both downloaded.
  - **Make them messy:** hide declared FKs (blind mode, already in code); optionally obfuscate names (cf. "Credit Without Context").
  - **Make them evolve:** timelines of 10–20 events per DB, drawn from EvoSchema's 10 operation types plus our 4 data mutations plus **benign controls** (inserts, additive columns). Questions are interleaved between events (this is Angle 2's generator).
  - Gold SQL is rewritten per version (automatic for rename/drop via sqlglot; human-checked sample for split/merge).
  - Optional external check: CL-Bench's DB-exploration stream (one migration, public).
- **Baselines:**
  - (B0) no memory (re-explore every question);
  - (B1) static memory, never invalidated;
  - (B2) full re-exploration on any change (ARGUS's current SQLite path);
  - (B3) table-level invalidation (ARGUS today on PostgreSQL);
  - (B4) outcome-triggered invalidation (LCG-style: invalidate on SQL error);
  - (B5) verify-on-read for every use (DCM-style; cost upper bound);
  - (Ours) dependency-scoped, dual-trigger, with repair.
  - Ablations: no repair, no statistical trigger, no push trigger.
- **Metrics:**
  - **Invalidation precision/recall**, against ground truth = re-exploring the mutated DB (already implemented).
  - **Stale-answer rate**: share of cached answers served that differ from the per-version gold, split into loud vs silent.
  - **Maintenance cost**: catalog reads, sampled rows, wall-clock time, and LLM calls avoided.
  - **Execution accuracy over time** (needs an LLM; budget it).
  - **False-alarm rate** on benign events.
  - **Break-even**: knowledge preserved vs re-derivation cost, as a function of DB size. This is our answer to "When Evidence Changes".
- **Compute:** everything except EX runs on a laptop with no API key. For EX, DeepSeek over about 2–3k questions × a few systems is affordable, but **get a cost estimate first**.

**Target venues:**
- Main track: VLDB / SIGMOD (fits the DB-systems framing).
- Workshops: aiDM@SIGMOD, TaDA@VLDB, the NeurIPS/ICLR table-representation workshop.
- If the LLM part is thin: CIKM short paper or EDBT.
- A student team should aim for a workshop or short paper first, then extend.

**Risks:**
1. **Scooping.** LCG, DCM and Env-Probing are each a step away. *Mitigation:* post a preprint early (arXiv) with C1 measurements, which are almost done.
2. **"Not novel":** answered by positioning against PostgreSQL / PRISM / ToMAS / DCM explicitly.
3. **Synthetic drift:** mitigate with EvoSchema's taxonomy, benign controls and CL-Bench.
4. **Ground-truth noise in BIRD FKs:** manually audit the disputed FKs.
5. **LLM cost:** keep the core metrics deterministic.

---

## Angle 2: an evolving, undocumented Text-to-SQL benchmark (resource paper)

**Working title:** *"EvoUndoc-SQL: A Benchmark for Text-to-SQL Agents on Undocumented Databases that Change Over Time"*

**Contribution statement.** Benchmarks either declare all keys (Spider, BIRD), stay static (BEAVER), perturb once (EvoSchema), or query only the final state (SynthCorp). We release a generator and a fixed benchmark that turn Spider/BIRD into **undocumented** DBs with **timelines** of schema and data events and **interleaved** questions with per-version gold SQL, evaluated in a persistent-agent protocol.
- **C1:** a generator with a typed event taxonomy (schema / data / semantic / benign) and automatic per-version gold-SQL rewriting with validation.
- **C2:** a protocol and metrics: EX-over-time, stale-answer rate (loud vs silent), invalidation P/R for systems that expose memory, maintenance cost.
- **C3:** baseline results for stateless, static-memory and ARGUS-style systems, plus evidence that FK-hidden versions change difficulty.

**Why it's new:** area f found no benchmark with all three properties (`lit/f_benchmarks.md` §3). MEM-SQL and SynthCorp ask for exactly this as future work.

**What to build:** extend `research/experiments/drift_staleness.py` into a timeline generator; add per-version gold-SQL rewriting with sqlglot; add a runner that feeds questions and events in order to any system through a small API.

**Experimental design:** the same data and baselines as Angle 1. Add human validation of a 10% sample of rewritten gold SQL, and report inter-annotator agreement.

**Venues:** NeurIPS Datasets & Benchmarks track, VLDB/SIGMOD experiments & analysis, ACL/EMNLP resource track.

**Risks:** gold-SQL rewriting errors (mitigate with validation by execution equivalence and human sampling); licences (BIRD is listed as CC BY-NC 4.0 in the paper and CC BY-SA 4.0 on the site, so check it; Spider is CC BY-SA 4.0 per its site, **not verified here**).

---

## 6–8 week plan (4 members)

Roles:
- **M1** — systems (ARGUS core)
- **M2** — benchmark/data
- **M3** — experiments/metrics
- **M4** — related work/writing + UI/demo

| Week | M1 systems | M2 benchmark/data | M3 experiments | M4 writing |
|---|---|---|---|---|
| 1 | Wire memory status into retrieval (fix D1). SQLite incremental path. | Timeline generator v0 from `drift_staleness.py`. Event taxonomy. | Reproduce §4.4–4.6 numbers. Finish the full BIRD run. | Re-run the key searches. Lock the related-work table. Audit the 28 disputed BIRD FKs by hand. |
| 2 | Dependency table for hypotheses and query log (sqlglot). | Per-version gold-SQL rewriting (rename/drop). | Metric scripts: invalidation P/R, stale-answer rate (loud/silent), cost. | Problem statement and motivation section with the C1 numbers. |
| 3 | Column-level invalidation. | Split/merge rewriting plus human check. Benign events. | Baselines B0–B3 on the timelines. | Draft the method section. |
| 4 | Statistical fingerprints and FK re-verification ("suspect" state). | Freeze benchmark v1 (Spider). | B4/B5 baselines. False-alarm rate. | **arXiv preprint of the measurement study (C1)**, to establish priority. |
| 5 | Rename/split repair. Honest confirmation (G9). | BIRD timelines. CL-Bench adapter (optional). | Full comparison plus ablations. Break-even vs DB size. | Figures. Write results. |
| 6 | LLM end-to-end runs (EX over time; cost-capped). | Release packaging and docs. | EX-over-time analysis. Calibration of join confidence (G10). | Full paper draft. |
| 7–8 | Bug fixes. Demo (PostgreSQL live listener on a real Postgres). | Licence check. Datasheet. | Robustness: seeds, DB sizes. | Internal review against the "reviewer attacks" in `03`. Submit to a workshop/conference. |
