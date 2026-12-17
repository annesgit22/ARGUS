# 02 — Related work (state of the art up to Dec 2026)

*Synthesis written by Claude from seven area reports. The full per-paper records (problem, method, assumptions, evaluation, stated limitations with quotes, links, BibTeX, query logs) are in `research/lit/`:*

| Area | File | Status of the search |
|---|---|---|
| a. Schema discovery / FK & join inference | `lit/a_schema_discovery.md` | Complete (~14 works read in full, 42 queries) |
| b. Memory / experience reuse | `lit/b_memory.md` | Complete (12 read in full or large part, 30 queries) |
| c. Schema evolution / drift / robustness | `lit/c_schema_evolution.md` | Complete (~12 read in full, 38 queries) |
| d. Semantic layers / ontologies | `lit/d_semantic_layers.md` | **Partial.** Agent stopped by a rate limit. NVIDIA Auto Ontology was analysed in depth (README, docs, source); other semantic-layer papers were **not fully checked**. |
| e. Verification / calibration / abstention / explanations | `lit/e_verification.md` | Mostly complete. The Semantic Scholar forward-citation chase failed (HTTP 429), so it was replaced by targeted 2026 searches. |
| f. Benchmarks and their assumptions | `lit/f_benchmarks.md` | Complete (about 30 benchmarks, 29 queries). Some licences are marked "not checked". |
| g. Industry systems | `lit/g_industry.md` | Mostly complete. Amazon Q/Quick, Dataherald and Pinterest are "not checked". |

**Reading rule:** anything marked ABSTRACT / SNIPPET / UNVERIFIED in the area files is *not* used below as evidence of novelty or non-novelty without saying so.

**Warning on dates:** many of the closest works appeared between **Aug and Dec 2026** (e.g. Living Context Graphs 16 Nov 2026, DCM/StaleWorld 30 Nov 2026, OntologyBench 7 Dec 2026, "Credit Without Context" 7 Dec 2026). This field is moving month by month. Re-run the key searches before submission.

---

## 1. Seed papers: verification

| Seed (as given) | Exists? | Correct reference / note |
|---|---|---|
| NVIDIA Auto Ontology | Yes (software, no paper) | github.com/NVIDIA/auto-ontology, Apache-2.0, first commit 2026-04-06, v1.4.0 on 2026-12-09, renamed from "GSF" 2026-09-23 |
| DBAutoDoc, arXiv 2603.23050 | Yes | ID correct |
| LLM-FK, arXiv 2603.07278 | Yes | ID correct |
| SchemaGraphSQL (EACL 2026 Findings) | Yes | Findings of EACL 2026 pp. 2585–2599. arXiv 2505.18363. Only the EACL version has the Spider 2.0-Lite / missing-FK results. |
| MEM-SQL, arXiv 2611.18338 | Yes | Your claim is **confirmed verbatim** (Sec. 7): *"HARE does not model schema drift … MEM-SQL is also evaluated with static memory, so how adding, updating and retiring memory affects performance in dynamic settings remains open."* |
| AgentSM, arXiv 2601.15709 | Yes | — |
| SDAM, arXiv 2608.12338 | Yes | Its arXiv date stamp (3 Jun 2026) is inconsistent with a 2608 ID. **Re-check before citing.** |
| MIRA, arXiv 2608.06950 | Yes | — |
| EvoSchema (VLDB 2025), arXiv 2603.10697 | Yes | PVLDB 18(10):3655–3668, 2025, doi 10.14778/3748191.3748222. The arXiv copy was posted later. |
| EvoAgent-SQL, doi 10.3390/sym18050792 | Yes | Symmetry 18(5):792 (2026). **Not about schema evolution**: "evolution" means learning from feedback. |
| "Verifying Text-to-SQL Queries under Changing Business Semantics", arXiv 2610.41090 | Yes | Zhu, Chen, Wang, Wang. 30 Oct 2026. No venue. |
| TrustSQL | Yes | arXiv 2403.15879 (Lee et al., KAIST). The venue is **unverified**; do not cite it as ICLR. |
| DriftBench (PVLDB vol 19) | Yes | "Toward Drift-Aware Database Benchmarking", PVLDB 19(8):1818–1825 (arXiv 2510.10858). It is about **data/workload drift for DB internals, not Text-to-SQL**. |

---

## 2. Area summaries (plain language)

### a. Schema discovery and FK/join inference
- **Classic, deterministic FK discovery is old and strong.** Rostin et al. 2009 (ML over features), Zhang et al. PVLDB 2010 (multi-column FKs), inclusion-dependency miners (SPIDER, BINDER, FAIDA, MIND), and Koehler & Link PVLDB 2025 ("meaningful" keys).
  - **Zhang 2010 already describes ARGUS's "small surrogate keys overlap by coincidence" problem**: an autoincrement 1–100 column sits inside an unrelated 1–10,000 key. They fix it with a randomness test (EMD / rank-sum).
  - So ARGUS's coincidence correction is **not new as an idea**. It has to be compared against that test.
- **LLM-era systems (2025–2026)**:
  - DBAutoDoc: LLM docs plus deterministic FK gates; 94.2% F1 with gates vs 71.7% LLM-only.
  - LLM-FK: multi-agent; prunes 2.46M candidate pairs to 2,306.
  - SchemaGraphSQL: LLM infers missing FKs from names only.
  - Nexus.
  - Tursio's Scalable Join Inference (2603.04176).
  - NVIDIA Auto Ontology: LLM proposes, data confirms with a containment check plus "join returns ≥1 row".
- **What none of them do:**
  - None reacts to schema change: all are batch runs over a snapshot. DBAutoDoc lists "incremental/continuous analysis" as future work.
  - None outputs calibrated per-join confidence.
  - None reuses the classic randomness test.
- **Name-only LLM FK inference is unreliable.** In one 2026 paper, only 17.5–17.9% of LLM FK candidates had admissible parents.

### b. Memory and experience reuse in Text-to-SQL agents
Many systems store reusable knowledge:
- MEM-SQL: templates, join keys, concept→column maps.
- SDAM: memory "anchored" to tables and columns.
- AgentSM.
- MIRA: repair memory, re-verified per use.
- Memo-SQL, LPE-SQL, RubikSQL: knowledge base with `last_verified`/`inactive_mark` fields but no procedure that drives them.
- TailorSQL: nightly rebuild.
- Crystallization: verified-query cards.
- **Living Context Graphs (LCG, 2611.20976)**: the **closest Text-to-SQL system to ARGUS**. It infers relationships from data, keeps confidence states, withdraws failed entries and lets them be re-earned.

**Key finding: every Text-to-SQL memory system is evaluated on static databases.** Memory is invalidated, if at all, only *after a failure* (LCG) or by a nightly rebuild (TailorSQL). Several papers say this is open: MEM-SQL Sec. 7; Cook et al. 2511.10674 ("memories based on outdated schema knowledge may become less reliable over time"); SQL Query Engine 2604.16511 ("An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension").

Outside Text-to-SQL, **agent-memory staleness is a hot 2026 topic**:
- **DCM/StaleWorld (2611.40585)**: memory with executable read-only "premise certificates" (including join keys) re-checked at read time. Unverified memory collapses by 65.0 points under silent drift.
- **Invalidation Contracts (2609.00243)**: version-stamped cached knowledge. Row-level eviction precision is 1.00 vs 0.25 for table-level.
- **Environment-Probing Curation (2609.11060) with CL-Bench (2606.05661)**: an LLM curator repairs SQL-agent memory after a hidden migration.
- PACMI, TEPA, "When Evidence Changes" (2610.03902).

### c. Schema evolution, drift and robustness
- **EvoSchema (PVLDB 2025)** quantifies how schema change hurts Text-to-SQL using 10 change types. Its fix is training-time robustness, with no detection and no memory.
- Dr.Spider, ADVETA, Spider-Syn and Spider-Realistic are static perturbation sets.
- "Same Data, Different Schemas" (aiDM@SIGMOD 2026): LLMs disagree across equivalent schemas.
- "Credit Without Context" (2612.11688, 7 Dec 2026): remapping names and keys costs up to 10 EX points, so models lean on memorised names.
- **Classic DB work already does dependency-tracked invalidation and rewriting**:
  - PostgreSQL plan cache;
  - PRISM/PRISM++ schema-modification operators with query rewriting;
  - ToMAS (mapping adaptation, VLDB 2003);
  - EVE (view synchronisation).
  - So **ARGUS cannot claim dependency-tracked invalidation itself as new**, only its application to LLM-inferred knowledge.
- DriftBench formalises data drift "over the same schema S" for DB internals only.
- **No Text-to-SQL work detects drift online and repairs LLM-derived knowledge.** No Text-to-SQL work handles value drift without DDL.

### d. Semantic layers / ontologies (partial search)
- **NVIDIA Auto Ontology** (read in depth from README, docs and code):
  - It drafts an ontology from catalog, query history and profiling. An LLM proposes FKs, which are kept "only if joining the two columns returns a row".
  - It serves the ontology through MCP, CLI and API, and its README claims #1 on BEAVER and BIRD-Interact.
  - **Schema change:**
    - Catalog re-ingest every 24 h, with an incremental diff.
    - Renames = drop+add, and **curation does not follow the rename** (stated in its own test file).
    - The semantic layer is compiled only for tables without a term.
    - Inferred FKs are not re-tested over time.
    - From **2026-12-06** it flags *certified SQL attributes* whose bound tables or columns were dropped, renamed or retyped (`dal/sql_attribute_reviews.py`). That is syntactic binding drift only, not value or semantic drift.
  - An independent eval (OntologyBench, 2612.10226) gives it a low semantic-join score: 0.40–0.43, vs 0.61–0.70 for Claude Code.
- "Verifying Text-to-SQL Queries under Changing Business Semantics" (2610.41090) handles *business-semantics* drift with verification witnesses. It explicitly leaves "a change in database constraints" untested (from area e).
- **Not checked** (agent stopped): academic semantic-layer / OBDA papers (BootOX, MIRROR, Ontop bootstrapping), metric-definition-drift papers.

### e. Verification, calibration, abstention, explanations
Relevant work by role:
- Abstention benchmarks and metrics: TrustSQL (penalty-based reliability score), PRACTIQ ("Unsupported Join" treated as unanswerable), AMBROSIA/AmbiQT (ambiguity).
- Calibration and confidence: Ramachandran & Sarawagi 2411.16742 (calibration "varies significantly across schema"), RTS 2501.10858 (conformal abstention on schema links), and trained verifiers that fall from 0.77–0.79 to ~0.66 AUROC on unseen schemas (2607.06799).
- **Verifiers with join features, binary and based on declared FKs only:** Sentinel (2610.04156, `bad_joins` against declared FKs), TraceSQL (2608.17795, catalog join-support).

Explanation studies:
- Explanations alone help little. Rai et al.: under 50% of wrong predictions caught.
- SQLucid is the main positive result, and participants struggled most with JOINs.

Open:
- **No work feeds graded confidence of an *inferred* join into answer confidence or abstention.** In an undocumented DB, declared-FK-based signals collapse: every join is "bad".
- **No work downgrades confidence when the schema changes.**
- **No user study tests whether join-provenance evidence helps users catch wrong joins.**

### f. Benchmarks
- Spider and BIRD declare FKs in every dev DB. Measured by the area-f agent: 93.8% (Spider dev) and 91.3% (BIRD dev) of gold join conditions match a declared key. Stripping the keys therefore gives a clean answer key.
- BEAVER (2026) has no declared FKs, but is static.
- EvoSchema has independent, unordered perturbations.
- LiveSQLBench has business-rule drift *between releases*.
- BIRD-Interact has state only within a task.
- SynthCorp (2611.14765) has a calendar of schema events, but questions only on the final snapshot.
- CL-Bench has one SQL stream with one hidden migration after Q20, over an obfuscated DB with 40 questions; it is an agent benchmark, not a Text-to-SQL one.
- **No benchmark combines undeclared keys, an evolution timeline, and questions interleaved with persistent agent state.**

### g. Industry systems
- **Every product keeps a verified-query memory:** Snowflake VQR, Genie trusted assets, Google verified queries, Bedrock curated queries, Fabric verified answers, Vanna pairs, WrenAI SQL pairs, Auto Ontology SQL attributes.
- **None of the docs checked describes automatic invalidation of those artefacts when the schema changes.**
  - Schema-change handling is manual re-sync (AWS), manual refresh with delete-only resolution (WrenAI), CI checks (dbt), or undocumented (Snowflake, Genie, Google).
  - The one partial exception is Auto Ontology's Dec-2026 binding check, found in the code.
- **No product checked uses DB-native change events** (DDL event triggers).
- **Most products require declared keys or hand-written joins.** Databricks: "If foreign key references are not defined … your agent might not know how to join". Google: "pre-join … rather than relying on the agent".
- Users have filed this exact need as GitHub issues:
  - Vanna #724: "If I delete a ddl, then the corresponding question_sql and doc related to this ddl must also be deleted". It was never resolved, and the repo was archived on 2026-03-29.
  - WrenAI #2702: deleted examples are still recalled.
  - WrenAI #2731: duplicate relationships collapse into one JOIN, which "produces silently wrong results".

---

## 3. Overlap matrix: ARGUS modules vs closest prior work

| ARGUS module | Closest prior work | They already do | ARGUS adds (honestly) |
|---|---|---|---|
| M1 Exploration / FK inference | DBAutoDoc; Auto Ontology; Zhang 2010; Koehler & Link 2025; LLM-FK; Tursio | Data-validated FK discovery, including the coincidence problem (Zhang 2010); LLM-scale pruning | Deterministic, LLM-free, per-FK **evidence vector** (inclusion, density, name tokens, uniqueness, sampled) and a confidence score. Measured: P 0.93 / R 0.83 on Spider dev, P 0.71 / R 0.64 on BIRD dev (blind). **Not novel on its own.** |
| M2 Schema graph & memory | LCG; MEM-SQL; SDAM; RubikSQL; Auto Ontology | Persistent per-DB knowledge, schema-anchored entries (SDAM), confidence states plus outcome-triggered invalidation (LCG) | Typed hypotheses (PK/FK/value domain) with evidence and a lifecycle including **STALE** set by catalog change. *But today the memory is write-only at answer time (audit D1).* |
| M3 Schema-RAG | CHESS, schema-linking work; SchemaGraphSQL; LinkedIn SQL Bot | BM25/embedding retrieval with graph expansion | Graph expansion over *inferred* edges. Not novel. |
| M4 Schema understanding | — | — | Not implemented (audit). |
| M5 SQL generation | DIN-SQL, MAC-SQL, CHESS, CHASE-SQL, etc. | Everything | Confidence-annotated join edges in the prompt (small). |
| M6 Validation & self-correction | Execution-guided repair (many); MIRA; TraceSQL; Sentinel | Error-driven repair, trained verifiers | Nothing beyond the standard; it is execution-error-only today. |
| M7 Drift detection | PostgreSQL plan cache / ToMAS / PRISM++ (classic); Invalidation Contracts (API agents); Auto Ontology 24-h re-ingest and Dec-2026 binding check; SQL Query Engine (proposed only) | Dependency-tracked invalidation inside DBMSs; version-stamped agent caches; periodic catalog diff | **DB-native push (event trigger → pg_notify) plus fingerprints, applied to LLM-agent knowledge, in Text-to-SQL.** No Text-to-SQL paper or product found does this. Granularity is table-level today; value drift is not handled. |
| M8 Reasoning & decision trace | TraceSQL; ScenarioBench; 2610.41090 witnesses | Traceable verification and replayable witnesses | Trace links answers to *schema hypotheses* (which inferred joins were used). Confidence is uncalibrated today. |

**The one-line verdict.** ARGUS's components are individually known. Its **combination**, which no surveyed paper or product has, is: (1) a Text-to-SQL agent whose schema knowledge is *self-inferred* on undocumented DBs, (2) kept as evidence-bearing hypotheses, (3) maintained by *DB-observed* change signals. The parts that are both open and supported by evidence are *maintaining* that knowledge (and cached answers) under schema **and** value drift, and *measuring* how well that maintenance works. See `03_gap_analysis.md`.
