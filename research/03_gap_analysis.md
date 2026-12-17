# 03 — Gap analysis

*Evidence sources: `02_related_work.md`, `lit/*.md` (each has a query log), and our own measurements in `01_codebase_audit.md` §4. Scores are 1–5: **N**ovelty, **I**mportance, **F**easibility (4 students, a few months, no paid LLM required for the core), and fit with **A**RGUS code.*

---

## 1. Lens 1: assumptions most prior work makes silently

| # | Silent assumption | Who assumes it (examples) | Is it violated in practice? (evidence) |
|---|---|---|---|
| A1 | **The schema is static during deployment** | All Text-to-SQL memory papers (MEM-SQL, SDAM, AgentSM, MIRA, LCG, RubikSQL: "schema … assumed to remain in-distribution") | Yes. Vendor docs say "whenever you make modifications to your database schema, you need to sync" (AWS). Vanna #724, WrenAI #2702. |
| A2 | **Keys are declared / joins are documented** | Spider and BIRD (FKs declared in every dev DB; ~91–94% of gold joins follow them); Genie, Looker, Fabric, dbt | Yes. BEAVER has none; Databricks troubleshooting says so; ARGUS's demo. |
| A3 | **Stored knowledge stays true unless a query fails** | LCG (failure-gated), SQL agents with error-driven repair | No. Our experiment: re-coding or rescaling data makes cached SQL *run and return different answers* with no error (150 / 1,034 Spider queries). |
| A4 | **Change announces itself** (DDL, version bump) | Invalidation Contracts (server signals), SQL Query Engine proposal, ARGUS itself | No. DCM/StaleWorld shows silent drift; our data mutations were 0/94 detected by ARGUS. |
| A5 | **Gold SQL is correct and stays correct** | Every EX benchmark | No. Under semantic drift, the gold SQL itself goes stale (our recode/rescale results). Abstention-label caveat in 2609.25938. |
| A6 | **One-shot setting**: each question is independent | Spider, BIRD, EvoSchema | No. Products keep verified-query memory across sessions (§g). |
| A7 | **Confidence is from the model, not the data** | Most calibration work; ARGUS's own formula | Partly. Verifiers lose AUROC on unseen schemas (2607.06799). |
| A8 | **Small schemas** | Vendors recommend "five or fewer tables" | No. WrenAI #2756: 2,730 models. |
| A9 | **Cloud LLM access to the data** | LLM-FK, DBAutoDoc, Auto Ontology | Sometimes not allowed (privacy). Not studied in depth here. |

Violations A1+A3+A4 together are the core of the gaps below.

## 2. Lens 2: harvested limitations and future work (grouped)

| Theme | Verbatim or near-verbatim statements |
|---|---|
| **Memory under schema change** | MEM-SQL §7: "HARE does not model schema drift … how adding, updating and retiring memory affects performance in dynamic settings remains open." Cook et al. §6: "memories based on outdated schema knowledge may become less reliable over time." SQL Query Engine §8.6: "An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension." Agent-memory survey 2603.07670: "Version tracking and schema validation on stored tool-use records are essential but rarely implemented." |
| **Incremental discovery** | DBAutoDoc §9: "incremental/continuous analysis integrated with CI/CD pipelines" as future work. BINDER: metadata "become quickly out-of-date". |
| **Invalidation granularity** | Invalidation Contracts §6.4–6.5: one-source-table limitation; proposes "derivation edges that link each cached suggestion to the schema columns it depends on". |
| **Benchmarks** | SynthCorp §7: "point-in-time state changes" as future work. MEM-SQL: "Future work could add such changes to test whether memory systems adapt." |
| **Drift in data, not schema** | DriftBench §6: "monitoring- and history-driven models that infer drift types and trigger conditions"; Liu et al. survey: value indexes need "continuous updates". |
| **Confidence and abstention** | 2610.41090 leaves "a change in database constraints" untested. RTS puts data drift out of scope. Sentinel's monitor must be rebuilt per DB. |
| **Inferred-join weighting** | SchemaGraphSQL: unweighted join paths as a limitation. Tursio: weights "need further analysis and tuning". |

## 3. Lens 3: cross-area combinations nobody covers

| Combination | Who covers one side | Who covers both? |
|---|---|---|
| Memory × schema evolution | Memory: MEM-SQL, SDAM, LCG. Evolution: EvoSchema. | Only partially: Env-Probing Curation (LLM curator, one migration, not Text-to-SQL-specific). **No Text-to-SQL paper.** |
| Memory × value drift | DCM (general agents), Invalidation Contracts (APIs) | **None in Text-to-SQL** |
| Self-inferred joins × confidence and abstention | FK discovery (a); abstention (e) uses *declared* FKs only | **None found** (area e, queries Q12, Q20) |
| Drift detection × confidence | Drift: c. Confidence: e. | **None found** (area e, G2) |
| Undocumented × evolving × interleaved benchmark | BEAVER (undocumented), EvoSchema / SynthCorp (evolving), CL-Bench (interleaved, 1 migration) | **None found** (area f) |
| Cached verified answers × catalog dependencies | Products keep VQR-style caches; DBMSs track plan dependencies | **None in Text-to-SQL** (area g) |

## 4. Lens 4: failure-driven evidence (our own measurements)

All of these come from real, deterministic runs on this machine (`01_codebase_audit.md` §4). None is estimated.

1. **Silent staleness from data drift.** On 20 Spider dev DBs, ARGUS's drift detector flagged **0 of 74** data-only mutations (re-code, rescale, orphan, new value). Every hypothesis that became false stayed "valid" in memory (76 missed). Cached gold SQL **ran without error but returned different results** for 150 of 1,034 queries (re-code) and 79 of 846 (rescale), where the real-world meaning had not changed. A partial BIRD run shows the same pattern.
2. **Over-invalidation from table-level granularity.**
   - Spider: renaming one FK column marked 125 hypotheses stale when 41 were truly invalid (84 over). Dropping a non-key column marked 116 stale when 13 were invalid (103 over).
   - BIRD (partial): dropping one non-key column marked 49 stale, and **0** were invalid.
3. **Cache-level granularity.** If one column changes, table-level invalidation discards on average **2.9× (Spider) / 6.5× (BIRD) more cached queries at the median** than column-level dependency tracking (mean 5.4× / 18.8×).
4. **Loud breakage is common too.** After one parent-table rename, 48% of a DB's cached gold queries error out (465/972 on Spider).
5. **Incremental refresh isn't cheaper on small DBs.** ARGUS's `apply_schema_changes` took 1.3–1.9 s in total vs about 1.1 s for full re-exploration on Spider (sum over DBs). Maintenance must be justified on large DBs or by preserved *learned* state, not by exploration time alone. This is relevant to "When Evidence Changes" (2610.03902), which finds re-reading can beat maintaining.
6. **Discovery quality on real benchmarks** (blind): Spider dev P 0.93 / R 0.83; BIRD dev P 0.71 / R 0.64. Discovery is good but imperfect, so *uncertain* joins are a real risk for answers.

## 5. Lens 5: industry vs academia
- Industry universally keeps **verified-query memory**, and no checked product invalidates it automatically on schema change. Users ask for it: Vanna #724, WrenAI #2702.
- Industry mostly **refuses to infer joins**: humans or declared keys are required. Academia assumes declared keys (Spider/BIRD). Undocumented DBs fall between the two.
- Industry's trust tools are certification badges and "verified" flags. Academic work has abstention benchmarks, but on declared schemas.
- **No product checked uses DB-native change events.** Auto Ontology polls every 24 h; from 2026-12-06 it checks certified-SQL bindings against the catalog.

---

## 6. Candidate gaps, tested hard

### G1. Drift-aware maintenance of self-inferred Text-to-SQL knowledge *and* cached answers (dependency-scoped, dual-trigger)

**Statement.** When an undocumented database changes, in its schema *or only in its data*, find exactly which pieces of an agent's learned knowledge (inferred joins, value domains, verified question→SQL pairs) depend on the changed objects. Then invalidate, repair or re-verify only those pieces, and measure how precisely and cheaply this is done.

**Simple explanation.** ARGUS learns "orders.customer_id joins customers.customer_id" and caches "how many orders from Europe → SQL". If someone renames `customer_id`, or re-codes 'Europe' to 'EU', the agent should know *which* memories and cached answers are now wrong, without throwing everything away and without missing silent changes.

**Concrete example (measured).** On Spider `world_1`-style DBs, re-coding a category column left the value-domain hypothesis "valid" and made cached SQL with `WHERE region='Europe'` silently return different answers. Dropping one unrelated column in BIRD `codebase_community` threw away 49 valid hypotheses.

**Status: Partly done. The combination is open.**

**Evidence:**
- *Done by others (pieces):*
  - Dependency-tracked invalidation inside DBMSs: PostgreSQL plan cache, PRISM++, ToMAS.
  - Fine-grained invalidation for API-agent memory: Invalidation Contracts, which proposes column-level edges as future work.
  - Verify-on-read certificates, including join keys, for general agents under silent drift: DCM/StaleWorld.
  - Outcome-triggered invalidation of Text-to-SQL knowledge: LCG.
  - LLM-curated repair after one migration: Env-Probing Curation on CL-Bench.
  - Binding checks for certified SQL against the catalog: Auto Ontology, Dec 2026.
- *Missing everywhere:*
  - In **Text-to-SQL**, knowledge that the agent *inferred itself on an undocumented DB*, maintained by **DB-observed** signals (DDL events/fingerprints **plus** statistical re-verification for no-DDL drift).
  - With an object→knowledge dependency index covering *both* hypotheses and cached answers.
  - Evaluated with **invalidation precision/recall, stale-answer rate and maintenance cost over a timeline**.
  - MEM-SQL, Cook et al. and SQL Query Engine all state this as open.
- *Queries:* b-log Q1–Q30 (e.g. "text-to-SQL memory invalidation schema change", "stale memory schema drift NL2SQL"), c-log (38 queries, e.g. "schema evolution text-to-SQL memory", "DDL event LLM agent invalidation"), g-log (Vanna/WrenAI issues). See `search_log.md`.

**Fit with ARGUS: 5.**
- Already in place: `Memory.mark_stale`, `DriftDetector._diff_table` (column-level diff), `apply_schema_changes`, `Explorer.refresh`, the listener, `query_log`, and `drift_staleness.py` as a harness.
- Missing:
  - a column-level dependency index;
  - query-log dependencies (sqlglot, as in `dependency_granularity.py`);
  - statistical fingerprints (distinct counts, top-k values, min/max, FK inclusion re-check);
  - a rename-repair rule;
  - wiring memory status into retrieval.

**Effort:** medium (about 4–6 weeks for the core, deterministic, no LLM needed for the main metrics).

**Reviewer attack.** "This is plan-cache invalidation and DCM rebranded for SQL. Also, 'When Evidence Changes' shows re-deriving is cheaper than maintaining."

**Answer:**
- (i) We claim the *application and measurement* (Text-to-SQL, self-inferred knowledge, cached NL answers), not the technique, and we cite PostgreSQL / PRISM / ToMAS / DCM / Invalidation Contracts as foundations.
- (ii) Unlike DCM, we combine push triggers (cheap, exact for DDL) with periodic statistical re-verification (for silent drift), and we show the trade-off empirically.
- (iii) We report a break-even analysis. Our own data already shows refresh is *not* cheaper on small DBs, so we will be honest that the value lies in preserving *learned* state (confirmed hypotheses, verified answers that cost LLM calls and human review) and in large DBs.

**Scores:** N 3 · I 4 · F 5 · A 5.

### G2. Value-distribution and semantic drift without DDL, linked to agent memory and past answers

**Statement.** Detect data-level changes that make stored Text-to-SQL knowledge or answers wrong even though the schema is identical (re-coded categories, unit changes, broken key containment, soft deletes), and link each change to the memories and answers it affects.

**Example.** `UPDATE regions SET name = 'EU' WHERE name = 'Europe'`. No DDL is run, and `SELECT … WHERE name='Europe'` now returns 0 rows. We measured 0/74 detection by ARGUS's current detector on Spider.

**Status: Verified open in Text-to-SQL. Done in general agents (DCM) and DB internals (DriftBench).**

**Evidence:**
- Area c, Q3: "In DB internals, yes; in Text-to-SQL, no."
- 2610.41090 handles *business-semantics* drift via verification, but its drift is in definitions supplied to the system, not data detected from the DB. It leaves constraint changes untested.
- CL-Bench includes partial back-fills and soft deletes, but evaluates agents, not a Text-to-SQL drift detector.

**Fit 5.** Explorer profiles already record distinct counts, examples, min/max and inclusion. A cheap "statistics fingerprint" plus periodic re-run of each FK hypothesis's inclusion query is a small extension.

**Effort:** small–medium.

**Reviewer attack.** "Data changes all the time, and most changes are legitimate. You will raise endless false alarms."

**Answer:** frame it as *hypothesis re-verification*: re-test only beliefs and answers that were *used*, and use thresholds and statistical tests (for example, the inclusion coefficient falling below the acceptance level). Report false-alarm rate on benign inserts (the control arm) as a first-class metric.

**Scores:** N 4 · I 4 · F 4 · A 5. *(Best folded into G1 as its second trigger.)*

### G3. A benchmark that is undocumented AND evolves along a timeline with interleaved questions

**Statement.** Build a reproducible benchmark generator. It takes Spider/BIRD DBs, strips FKs and optionally obfuscates names, then applies a *timeline* of schema and data changes (EvoSchema's 10 operation types plus our data mutations, with benign control events). Questions are interleaved between change events, and each question has a gold SQL **re-written per version**.

**Status: Verified open.** Area f: "no existing benchmark combines (i) undeclared keys, (ii) an evolution timeline, (iii) questions interleaved with persistent agent state." Closest partial works: CL-Bench (one migration, 40 questions, one DB, agent reward), SynthCorp (calendar, final-snapshot questions), EvoSchema (independent perturbations), BEAVER (undocumented, static).

**Fit 5.** `drift_staleness.py` already applies mutations and measures cached-SQL breakage. EvoSchema's released perturbed BIRD data could seed the per-version gold SQL.

**Effort:** medium (per-version gold-SQL rewriting is the hard part; renames and drops can be rewritten automatically with sqlglot; splits and merges need review).

**Reviewer attack.** "Synthetic mutations are not real evolution."

**Answer:** use EvoSchema's validated change taxonomy, include real evolution histories where available (PRISM's Wikipedia and Ensembl histories are cited in area c, though their access is not checked), and report results separately per mutation type.

**Scores:** N 4 · I 4 · F 4 · A 5.

### G4. Abstention driven by the strength of evidence for self-inferred joins

**Statement.** Use the per-join evidence vector (inclusion, coincidence correction, name evidence, uniqueness, sampled or not, last verified) to decide whether to answer, warn or abstain, and calibrate it.

**Status: Verified open (with a caveat).** Area e, G1: join-aware abstention exists only as *binary, declared-FK* features (Sentinel `bad_joins`, TraceSQL, PRACTIQ "Unsupported Join"). These collapse on undocumented DBs. No graded inferred-join confidence feeds answer abstention (queries Q12, Q20; one SNIPPET-level lead is not checked).

**Caveat:** on BIRD *with* declared FKs, join count barely affects accuracy (2607.06799). We must show the effect when FKs are hidden.

**Fit 4.** ARGUS computes the evidence (`explorer._score`) and already uses min-join-confidence in `_confidence`. It lacks calibration and abstention.

**Effort:** medium. **The end-to-end part needs an LLM** to generate SQL. Join-level calibration (does confidence predict a true FK, against benchmark ground truth) is doable without one.

**Reviewer attack.** "This is just using FK-classifier probability as a feature."

**Answer:** the contribution is (a) calibrated join confidence on undocumented DBs, (b) its propagation through join *paths* to answer-level risk–coverage under TrustSQL-style penalties, and (c) its decay on drift (G1×G4).

**Scores:** N 4 · I 3 · F 3 (LLM budget) · A 4.

### G5. Lazy, question-driven exploration for very large schemas

**Statement.** Explore only the part of the schema a question needs, and grow the knowledge over time.

**Status: Partly done.** Agentic exploration exists (ReFoRCE column exploration, Spider-Agent, CL-Bench's query budget). LLM-FK and Tursio address scale by pruning. Not deeply searched (**partly "not checked"**).

**Fit 3.** ARGUS explores everything up front.

**Reviewer attack:** "Spider 2.0 agents already explore on demand."

**Scores:** N 2 · I 3 · F 3 · A 3.

### G6. Privacy-preserving discovery with deterministic methods or small local models

**Status: Largely already done.** Classic FK discovery (Rostin, Zhang, BINDER, Koehler & Link) is deterministic and local. DBAutoDoc shows deterministic gates beat LLM-only. ARGUS's discovery is LLM-free, but that is not new.

**Reviewer attack:** "Classic profiling has done this since 2009." That is correct.

**Scores:** N 1 · I 3 · F 5 · A 5. *Use it as a property of the system, not a contribution.*

### G7. Evidence-grounded explanations that measurably help users catch wrong answers

**Status: Verified open for join provenance specifically.** Area e, G3: explanation studies show little benefit (Rai et al.: under 50% of wrong answers caught). SQLucid helps, but JOINs remain hardest. No study shows users *join evidence strength*.

**Fit 4.** There is a UI with evidence panels.

**Effort:** a user study needs ethics approval, participants and LLM outputs.

**Reviewer attack:** "Small user study, students not analysts."

**Scores:** N 4 · I 3 · F 2 · A 4. *A good follow-up, too risky for the main paper.*

### G8 (own). Repair instead of evict: mapping observed DDL to schema-modification operators to rewrite hypotheses and cached SQL

**Statement.** When the change is a rename, column split or table split, *rewrite* the affected hypotheses and cached SQL (as PRISM++ does for queries) instead of discarding them, then re-verify cheaply.

**Status: Partly done.** It is classic for declared query workloads (PRISM++, ToMAS). No work found does it for LLM-derived knowledge (area c, "Repair, not just evict"). Auto Ontology says curation "does not follow the rename".

**Fit 5.** The drift diff plus sqlglot rewriting covers it. A rename is detected as drop+add today, so a rename detector (same type, same value fingerprint) is needed. That is cheap with profiles.

**Reviewer attack:** "Rename detection is heuristic." Answer: report rename-detection precision and recall; fall back to evict.

**Scores:** N 3 · I 3 · F 4 · A 5. *Best folded into G1.*

### G9 (own). Closing the learning loop correctly: "it executed" ≠ "it is true"

**Statement.** Today ARGUS (and many systems) treat successful execution as confirmation. Measure how often execution-confirmed beliefs are wrong, and use result-level checks (empty results, cardinality explosion after a join, inclusion re-check) as confirmation instead.

**Status: Partly done.** LCG uses verified answers (needs gold); Sentinel and TraceSQL verify answers. Not checked specifically for hypothesis confirmation.

**Fit 5. Scores:** N 2 · I 3 · F 4 · A 5. *Engineering fix plus an ablation inside G1.*

### G10 (own). Calibrated confidence for inferred FKs on real benchmarks

**Statement.** Calibrate ARGUS's FK confidence against Spider/BIRD ground truth, compare to the Zhang 2010 randomness test, and correct BIRD's incomplete FK labels by manual audit.

**Status:** Area a, G3: confidence on inferred joins is uncalibrated everywhere. Zhang 2010 exists for the coincidence part.

**Fit 5. Effort:** small (deterministic, data downloaded).

**Scores:** N 2 · I 3 · F 5 · A 5. *A supporting result for G4/G1, not a paper by itself.*

---

## 7. Scoreboard

| Gap | Status | N | I | F | A | Total |
|---|---|---|---|---|---|---|
| **G1** drift-aware, dependency-scoped maintenance (with G2 + G8 folded in) | Partly done; **combination open** | 3 | 4 | 5 | 5 | **17** |
| **G3** undocumented + evolving + interleaved benchmark | Verified open | 4 | 4 | 4 | 5 | **17** |
| G2 value/semantic drift linked to memory (stand-alone) | Verified open in Text-to-SQL | 4 | 4 | 4 | 5 | 17 |
| G4 evidence-driven abstention for inferred joins | Verified open (one lead not checked) | 4 | 3 | 3 | 4 | 14 |
| G8 repair-not-evict | Partly done | 3 | 3 | 4 | 5 | 15 |
| G7 join-evidence explanations user study | Verified open (narrow) | 4 | 3 | 2 | 4 | 13 |
| G10 calibrated FK confidence | Partly done | 2 | 3 | 5 | 5 | 15 |
| G9 execution ≠ confirmation | Partly done | 2 | 3 | 4 | 5 | 14 |
| G5 lazy exploration | Partly done / not fully checked | 2 | 3 | 3 | 3 | 11 |
| G6 privacy-preserving deterministic discovery | Already done | 1 | 3 | 5 | 5 | 14 |

**Not supported, and dropped:** "ARGUS's FK inference / coincidence correction is novel" (Zhang 2010). "DDL-triggered invalidation is novel" as a technique (DBMS plan caches). "Persistent schema memory is novel" (LCG, MEM-SQL, SDAM).

**Scoop risk:** high. LCG (Nov 2026), DCM (Nov 2026) and Env-Probing (Sep 2026) are all one step away from G1. Speed matters.
