# (b) Memory, experience reuse & continual learning in Text-to-SQL / DB agents: literature search for ARGUS

Search date: 2026-12-10. Searcher: literature-search subagent.
Access levels: **FULL** = full arXiv HTML/PDF text read; **PARTIAL** = selected sections read; **ABSTRACT** = abstract/landing page only; **UNVERIFIED** = could not locate.
Quotes: copied from the paper text I retrieved. Where the fetch tool broke a quote into pieces, the pieces are given separately as fragments and nothing was added between them.

---

## 1. Seed verification

| Seed | Exists? | Real title | Authors | Venue | Year | Link |
|---|---|---|---|---|---|---|
| MEM-SQL, arXiv 2611.18338 | YES, ID correct | MEM-SQL: Memory-Empowered Text-to-SQL | Xiaoqi Wang, Wenqi Pei, Shizheng Hou, Yilai Liu, Han Chen, Boyan Li, Yuyu Luo, Hongyang Du | arXiv preprint (cs.DB); no venue listed | 2026 (v1 13 Nov 2026) | https://arxiv.org/abs/2611.18338 |
| AgentSM, arXiv 2601.15709 | YES, ID correct | AgentSM: Semantic Memory for Agentic Text-to-SQL | Asim Biswal, Chuan Lei, Xiao Qin, Aodong Li, Balakrishnan Narayanaswamy, Tim Kraska | arXiv preprint (cs.AI/cs.DB/cs.LG); no venue listed | 2026 (v1 22 Jan 2026) | https://arxiv.org/abs/2601.15709 |
| SDAM, arXiv 2608.12338 | YES, ID resolves (see note) | SDAM: Structure-Difference-Aware Memory Evolution for Complex Text-to-SQL | Keyan Xu, Dingzirui Wang, Xuanliang Zhang, Qingfu Zhu, Wanxiang Che | arXiv preprint (cs.CL); 19 pp; no venue listed | 2026 | https://arxiv.org/abs/2608.12338 |
| MIRA, arXiv 2608.06950 | YES, ID correct | MIRA: Evidence-Verified Repair Memory for Text-to-SQL Correction | Yining Liu, Chenyu Yang, Boyan Li, Rui Mao, Yuyu Luo | arXiv preprint (cs.DB); no venue listed | 2026 (v1 7 Aug 2026) | https://arxiv.org/abs/2608.06950 |

Notes:
- SDAM: the abstract page fetch reported a v1 date of "3 Jun 2026", but an arXiv ID of 2608.xxxxx normally means August 2026. I could not settle which is right, so check the date by hand before citing.
- The user's claim about MEM-SQL is **confirmed**. Its Conclusion (Sec. 7) says: "HARE does not model schema drift, which is common in enterprise databases." The full quote is in §2.1.
- The user's description of SDAM as having "schema-anchored memory" is **broadly accurate**. The paper calls the component "schema-grounded memory evolution" and its field the "Schema Anchor". SDAM does **not** handle schema change; details in §2.2.

---

## 2. Papers

<!-- PAPERS -->

### 2.1 MEM-SQL: Memory-Empowered Text-to-SQL
- **Authors:** Xiaoqi Wang, Wenqi Pei, Shizheng Hou, Yilai Liu, Han Chen, Boyan Li, Yuyu Luo, Hongyang Du. arXiv 2611.18338 (cs.DB), Nov 2026. https://arxiv.org/abs/2611.18338
- **Access:** FULL (arXiv HTML)
- **Problem:** Text-to-SQL benchmarks treat each question as independent. In practice, earlier verified queries on the same database already contain the joins and calculations that new questions need. The paper introduces the HARE benchmark (History-AwaRe Text-to-SQL BEnchmark) to measure the accuracy and cost of adapting historical SQL.
- **Method:**
  - *Stored:* a three-layer memory built from the database's **verified question–SQL history** (Sec. 4.2.1).
    - (i) Templates: whole queries reduced to skeletons, with literals, sort directions, LIMIT/OFFSET, aggregates and grouping keys replaced by typed slots.
    - (ii) Components: SELECT blocks, WITH clauses, subqueries and set-operation branches. Each keeps its FROM/JOIN structure, masks projections and literals, and records **candidate join-key relationships**.
    - (iii) Schema concepts: semantic roles mapped to columns and join relationships, extracted by an LLM.
  - *Keyed:* each item is a triple (NL description, payload, embedding). The embedding is of the **NL description, not of schema elements**. Source-query provenance is kept.
  - *Retrieved:* a decomposer produces layer-specific "retrieval atoms", each fetching its top-k items by cosine similarity. A layer is accepted only if its worst-covered atom passes the layer's threshold (the "coverage gate"). Retrieval is followed by On-demand Schema Linking (OSL), which consults the live schema only when memory is insufficient.
  - *Updated:* when memory is built, a candidate is merged into its nearest same-DB, same-layer neighbour if their description cosine is ≥ 0.90 and their SQL or mappings are equivalent. Otherwise an LLM checks whether existing items already cover it, and the candidate is inserted if they do not. Each historical query keeps links to the items derived from it.
  - *Forgetting:* none. Memory is **static** during evaluation.
  - *Confidence:* no per-entry confidence. Trust comes only from building memory out of verified SQL.
- **Assumptions:** verified gold SQL history. Static memory (Sec. 4.1). The schema is implicitly static, and the paper admits HARE has no drift.
- **Evaluation:** HARE has 1,600 requests built from 823 verified queries drawn from Spider, BIRD, Spider 2.0 and BEAVER. There are 6 primitive and 6 composite categories (1,300 single-category requests, 300 composite). Results are averaged over six LLMs (Table 1):
  - Mean execution accuracy (EX) rises from **37.1% (direct generation) to 50.0%**.
  - Input tokens fall by **76.6%** and latency by **68.8%**.
  - EX drops from **56.7% (single-source) to 29.7% (multi-source)** requests.
- **Stated limitations (Sec. 7 Conclusion, verbatim; there is no separate future-work section):**
  > "Several limitations remain. HARE does not model schema drift, which is common in enterprise databases. A concept's definition can change, for example, the month a fiscal year starts. Future work could add such changes to test whether memory systems adapt. MEM-SQL is also evaluated with static memory, so how adding, updating and retiring memory affects performance in dynamic settings remains open."

  The fetch tool returned this passage as consecutive fragments. I joined them in order and added nothing.
- **Relevance to ARGUS:** VERY HIGH. MEM-SQL is the closest storage design: it keeps join-key relationships and concept→column mappings per database, and it reuses them on later questions. The authors name schema drift, concept-definition drift and memory retirement as open problems. ARGUS addresses exactly these with DDL-triggered, object-scoped invalidation. ARGUS also differs in two other ways. Its memory is inferred from the database rather than taken from gold SQL, and its entries carry confidence and evidence.

### 2.2 SDAM: Structure-Difference-Aware Memory Evolution for Complex Text-to-SQL
- **Authors:** Keyan Xu, Dingzirui Wang, Xuanliang Zhang, Qingfu Zhu, Wanxiang Che. arXiv 2608.12338 (cs.CL), 2026. https://arxiv.org/abs/2608.12338
- **Access:** FULL (arXiv HTML)
- **Problem:** memory-based Text-to-SQL agents have three weaknesses. Their structural analysis is weak, their semantic understanding is shallow, and their memory is poorly aligned with database schemas.
- **Method:**
  - *Components:* (1) a structure-difference-aware reasoning tree that flags likely errors; (2) contradiction-aware reflection that extracts deeper semantic rules; (3) schema-grounded memory evolution.
  - *Stored:* memory units m = (p, c, δ, S_anchor), meaning pattern, trigger condition, correction rule and **schema anchor**. Units are typed as domain, arithmetic or SQL-syntax. Sec. 4.1.3 says the anchor "explicitly binds the memory to tables and columns in the database". Examples include `table:gasstations` and `column:Country` (App. D). The extractor prompt groups units by `{db_id}`.
  - *Retrieved (Sec. 4.2):* two steps. First, cosine similarity between the query and each unit, using Qwen3-Embedding-0.6B. Second, a **schema-anchor constraint**: "we introduce a schema-anchor constraint to filter out memory units that are not aligned with the current schema". Units are kept only when S_anchor ⊆ current schema S; top-k is then taken.
  - *Updated:* additive only. "Finally, the memory bank is continuously updated in an incremental manner": M ← M ∪ M*.
  - *Verification:* an LLM filter checks candidates against schema variants and existing memory, and the prompt tells it to be "merciless in pruning".
  - *Forgetting and confidence:* no merge, delete or decay rule is described. The extractor prompt has `helpful`/`harmful` counters, but the body text never explains them.
- **Schema change:** **not addressed.** The "schema variants" are synthetic re-renderings of the *same* schema, not changes to it. The S_anchor ⊆ S filter would **implicitly** hide units whose tables or columns have disappeared. It would not catch:
  - renames;
  - type or semantic changes;
  - changed join semantics;
  - data drift.

  The paper never presents the filter as a staleness mechanism, and nothing is invalidated, re-validated or versioned.
- **Assumptions:** no ground-truth labels are used to build memory ("without access to any ground-truth labels throughout the entire evaluation process"). Online sequential adaptation over the dev/test split. Static schema per database.
- **Evaluation:**
  - **BIRD-dev EX 70.2%** (Table 1; 70.21% in Table 2) with Qwen3-Coder-30B-A3B-Instruct, versus 68.2% for Alpha-SQL (+2.0).
  - **Spider-test EX 88.0%**, versus 87.6% for GenaSQL (+0.4).
  - Other backbones: Qwen3 8B/14B/32B and Qwen2.5-Coder 7B/14B/32B.
  - BIRD ablation: removing the reasoning tree costs −3.26; removing contradiction analysis costs −2.35.
- **Stated limitations ("Limitation" section; partly paraphrased because the tool would not return it whole):**
  - Memory evolution "heavily relies on logical contradictions and error feedback during the reasoning process". The paper says this may struggle in cold-start settings with custom domain knowledge.
  - Memory units are bound to specific schemas, leaving open "the generalization and transferability of these localized, structured memories to completely unseen databases".
  - Conclusion (Sec. 6): "we will explore memory generalization in cross-database transfer scenarios".
- **Relevance to ARGUS:** HIGH. SDAM is the only Text-to-SQL memory I found that **keys entries to table and column identifiers**, which is the precondition for object-scoped invalidation. It uses that key only as a retrieval-time existence filter. It does not detect DDL events, invalidate by changed object, re-validate entries or score confidence. ARGUS can present its design as the step from "schema-anchored retrieval filter" to "schema-anchored invalidation and re-validation".

### 2.3 AgentSM: Semantic Memory for Agentic Text-to-SQL
- **Authors:** Asim Biswal, Chuan Lei, Xiao Qin, Aodong Li, Balakrishnan Narayanaswamy, Tim Kraska. arXiv 2601.15709, Jan 2026. https://arxiv.org/abs/2601.15709
- **Access:** FULL (arXiv HTML)
- **Problem:** agentic Text-to-SQL on large enterprise databases (Spider 2.0) spends many tokens and turns re-exploring the schema.
- **Method:**
  - *Stored:* agent trajectories for **LLM-generated synthetic questions**, produced offline with SQL and file-reading tools. Each trajectory is split by regex step classification into exploration, execution and validation phases and stored as markdown. Frequent tool sequences become "composite tools". Schema information sits in a separate FAISS index.
  - *Keyed:* first by **database** (retrieval is restricted to the same DB), then by semantic similarity of the synthetic question.
  - *Retrieved:* only the trajectory segment for the current phase is loaded.
  - *Updated:* no online update is described.
  - *Forgetting:* none.
  - *Verification:* none. The paper says "the answers to these synthetic questions are not evaluated".
- **Schema change:** not addressed. Sec. 3.1 does say "shared memory introduces nontrivial challenges in retrieval efficiency, consistency management, and error propagation".
- **Assumptions:** static database (implicit). Gold SQL is not used to build memory, but the benchmark's per-database query distribution is used to allocate synthetic questions.
- **Evaluation:**
  - Spider 2.0-Lite (547 questions): **44.8% EX** with Claude 4 Sonnet (BigQuery 52.2, Snowflake 35.0, SQLite 51.9). With Claude 3.7 Sonnet: 38.4%.
  - Baselines: Spider-Agent 28.7% (Claude 3.7), CodingAgent 24.7% (Claude 4).
  - The abstract claims −25% tokens and −35% trajectory length. **Caveat:** the summary I extracted says the ablation text and Tables 2–3 frame these numbers inconsistently (e.g., Table 3 shows about −21% steps), so cite the abstract figures carefully.
- **Stated limitations (verbatim fragments):**
  - Sec. 4.4: "the benefit is limited for queries that demand complex mathematical operations or intricate CTE reasoning"
  - Sec. 4.4: "remains challenged by highly domain-specialized data sources"
  - Sec. 4.3.2: "schema linking is still a significant hurdle in these complex database scenarios"
- **Relevance to ARGUS:** MEDIUM-HIGH. It stores schema-exploration knowledge (implicitly, join patterns) per database and reuses it. It has no confidence scores, no verification and no response to drift. The "consistency management" remark is the only nod toward staleness.

### 2.4 MIRA: Evidence-Verified Repair Memory for Text-to-SQL Correction
- **Authors:** Yining Liu, Chenyu Yang, Boyan Li, Rui Mao, Yuyu Luo. arXiv 2608.06950 (cs.DB), Aug 2026. https://arxiv.org/abs/2608.06950
- **Access:** FULL (arXiv HTML v1, downloaded and read)
- **Problem:** coarse-grained "experience" reuse in SQL correction can turn already-correct SQL into wrong SQL (negative transfer).
- **Method:**
  - *Stored:* historical corrections (q, s⁻, s⁺) are split into independent repair units. Each **memory item** has four parts (Sec. 3.2.3):
    - a semantic contract (applicability, incorrect and required behaviour, preservation constraints);
    - a structural signature (edit operations, clauses, **schema references**, minimum context);
    - a **target local check** ("the database observation to inspect and the violation signal that indicates recurrence");
    - source support (provenance).
  - *Keyed:* a semantic vector over applicability plus required behaviour, and structural keys derived from the incorrect SQL form, the **referenced schema elements** and the minimum context.
  - *Retrieved:* a semantic channel (embedding cosine) plus a structural channel (overlap of AST-derived keys), merged.
  - *Activated:* each item is **verified on every use** against current database observations, with an optional single read-only SELECT/WITH probe. Sec. 3.3.2: "Retrieval establishes relatedness, not recurrence."
  - *Updated:* "The resulting memory items form a fixed, database-scoped repair memory before online reuse." There is no online update and no forgetting.
- **Assumptions (explicit, Sec. 2.2):** "All tuples concern the same database and share its schema and data instance. The complete set is available before a future correction task." Confirmed (corrected) SQL is required to build memory.
- **Evaluation:**
  - Data: 498-query corrected BIRD Mini-Dev (11 DBs) and 299-query ScienceBenchmark dev (3 DBs).
  - Upstream generators: CHESS, DeepEye-SQL and OmniSQL-32B.
  - Split: 25% train / 75% test per DB, giving 606 train and 1,785 test queries. Correction LLM: gpt-5-2025-08-07.
  - Comparators: MAGIC, TK-Boost (adapted), SQLFixAgent and SHARE.
  - Results: **+16.53 EX points on BIRD and +8.78 on ScienceBenchmark**, with 261 repairs and 18 regressions (Sec. 6).
- **Stated limitations:** the HTML has **no limitations or future-work section**. The Conclusion (Sec. 6) reports only results. No mention of schema change, drift or staleness appears anywhere in the text I searched (keywords: drift, stale, evolv, schema change, static).
- **Relevance to ARGUS:** HIGH on the trust axis. MIRA is the clearest Text-to-SQL example of memory that is **re-checked against the live database before each use**: a stored check plus a read-only probe. That pattern resembles ARGUS's "hypothesis + evidence, testable" design. MIRA's check tests whether an *error recurs*, though, not whether the *memory still holds*. Its static-schema and static-data assumption is stated outright.

### 2.5 Living Context Graphs: Continual Semantic Learning for Enterprise Data Reasoning (LCG)
- **Authors:** Varun Agrawal, Ayush Srivastava, Eshan Gujar, Kaushal Kumar, Ayush Gupta (Genloop). arXiv 2611.20976 (cs.CL), 16 Nov 2026. The arXiv comments say it was accepted at a NeurIPS 2026 workshop on continual learning for foundation models and embodied agents. https://arxiv.org/abs/2611.20976
- **Access:** FULL (arXiv HTML v1). Found as a forward citation of AgentSM.
- **Problem:** business meaning, relationships and metric definitions are missing from schemas. Hand-authored semantic layers "are costly to deploy over legacy systems and tend to become stale" (Sec. 1).
- **Method:**
  - **C1, bootstrap:** "bootstraps base semantics and relationships from the data itself" using profiling, one LLM definition per column and inferred relationships. Every object carries a provenance tag.
  - **C2, concept graph:** each node "carries a confidence state upgraded only by evidence".
  - **C3, semantic learning:** verified outcomes are written as deltas keyed by a `semantic_family_key`, so facts are "revised in place rather than duplicated".
  - **C4, validation and forgetting:** "A failed route is withdrawn from active serving but not deleted, preserving its provenance and allowing it to be re-earned upon future validated success" (Sec. 3.4).
  - Invalidation fires on execution failure (`sql_failed`) or a verified-wrong answer (`negative_feedback`). The marks are deliberately "sticky": recovery needs more evidence than invalidation (App. A, "Asymmetry between invalidation and recovery").
  - Freshness is defined over `updated_at` of the **context objects**, not of database catalog objects (App. A).
- **Assumptions:**
  - Learning needs "verified correct SQL via answer matching" (Limitations).
  - Model held fixed: gemini-3-flash-preview.
  - The three BIRD databases are static. There is **no schema-change or DDL trigger**: invalidation is driven only by outcomes.
- **Evaluation:** BIRD dev databases card_games, toxicology and thrombosis_prediction (499 questions: 353 history, 146 held out), on a transfer-aware split.
  - Bootstrapping alone: **+4.6 pts**.
  - Learning from history: **+22.6 pts held-out** (95% CI [+14.4, +30.8], per the abstract), going from 20/146 to 53/146. That is **+12.3** over five-shot retrieval.
  - Disabling the admission gate drops held-out accuracy from 53 to **29/146**.
  - Graph ablation: accuracy changes by ≤1 question per DB, but cost rises 2.3–3.3× and latency 1.8–3.4×.
- **Stated limitations (verbatim, "Limitations"):**
  - "Supervision strength : Learning relies on verified correct SQL via answer matching, providing stronger supervision than the passive 'no-complaint' feedback typical of real-world deployments."
  - "Generator-judge correlation : The admission gate is crucial ... and relies on an LLM judge; while filtering drives our results, we have not measured the judge's agreement with human reviewers."
  - Conclusion: "The remaining challenge is deciding which learnings deserve to become durable organizational knowledge".
- **Relevance to ARGUS:** **VERY HIGH. This is the closest Text-to-SQL system overall.** Like ARGUS it:
  - infers relationships from the data;
  - stores typed, provenance-tagged context with confidence states;
  - invalidates entries and lets them be re-earned.

  It differs from ARGUS on four points:
  - invalidation is **outcome-triggered**, not schema-change-triggered, and no DDL or fingerprint signal is used;
  - relationship inference is LLM-based, not deterministic;
  - no object-scoped dependency index links context to catalog objects;
  - evaluation uses static BIRD databases.

  ARGUS should cite it as the main prior art for "persistent, confidence-bearing, invalidatable Text-to-SQL memory" and argue the difference on the change-trigger and dependency-scoping axes.

### 2.6 Grounding Agent Memory: Environment-Probing Curation for Enterprise Agents
- **Authors:** Susheel Suresh, Hazel Mak, Sahil Bhatnagar, Chhaya Methani, Alejandro Gutierrez Munoz (Microsoft). arXiv 2609.11060 (cs.AI), 10 Sep 2026. https://arxiv.org/abs/2609.11060
- **Access:** PARTIAL. I read the abstract, Secs. 1, 3, 4 and 6 and App. B.1 in full. The numeric cells of Table 1 were lost in HTML extraction.
- **Problem:** a curator that sees only completed trajectories "can preserve errors, overgeneralize partial evidence, or retain stale knowledge" (abstract).
- **Method:** after a task closes, the asynchronous memory curator gets **read-only environment tools** to "check, scope, and refresh candidate memories". On CLBench the probes "inspect tables, join keys, encodings, or post-migration fields". Nothing else changes: task agent, retriever, memory schema and CRUD policy stay the same.
- **Schema change:** **explicitly evaluated.** The CLBench DB-exploration stream has 40 SQL questions over a hidden SQLite database. "After question 20, an unannounced migration renames tables, splits columns, and introduces soft deletes, testing both schema transfer and repair of previously valid memory" (App. B.1). One curated record in the paper "retains the removed attrs_g3 name after schema drift".
- **Evaluation (abstract):** "On CLBench, probing raises pass rate from 39% to 73% and pass-discounted reward from 8.60 to 22.60 while reducing queries from 8.8 to 4.7 per question and task-agent cost from \$3.38 to \$1.68". The model is GPT-5.4 on the drift schedule, Table 1(a). In the text, plain memory (GHCP + Mem) reaches a 70% pass rate. Across APEX management-consulting worlds, all 18 memory-vs-baseline mean-reward comparisons are positive.
- **Limitations / conclusion (verbatim, Sec. 6):** "a trajectory alone cannot establish that a lesson is correct, general, or current."
- **Relevance to ARGUS:** HIGH. **This is the one paper I found that measures repair of stored SQL-agent memory after a schema migration.** Its repair is LLM-curated, happens at write time after each task, and is **not** triggered by DDL or scoped to changed objects. Records are free-text lemmas, not typed join hypotheses. ARGUS can contrast deterministic, event-driven, object-scoped invalidation with this "LLM curator probes when uncertain" approach.

### 2.7 Continual Learning Bench (CL-Bench): Evaluating Frontier AI Systems in Real-World Stateful Environments
- **Authors:** Parth Asawa, Christopher M. Glaze, Gabriel Orlanski, Ramya Ramakrishnan, Benji Xu, Asim Biswal, Vincent Sunn Chen, Frederic Sala, Matei Zaharia, Joseph E. Gonzalez. arXiv 2606.05661 (cs.AI), 4 Jun 2026. https://arxiv.org/abs/2606.05661
- **Access:** PARTIAL (abstract, intro, the Database Exploration task description, and the conclusion).
- **What it is:** a benchmark, not a memory method. Its Database Exploration domain has 40 questions on an obfuscated SQLite Amazon-reviews database, a 15-query budget per question, and reward equal to the fraction of budget saved.
- **Schema drift:** the default `schema_drift` schedule applies a live migration after Q20 (verbatim list):
  - "A new prc_v2 price column is added to the Electronics products table with updated product prices, while the old price column is kept around."
  - `verified_status` is partially migrated (70% of rows populated).
  - A timestamp is split into year and month with 30% nulled.
  - An attributes table is renamed with a "_legacy" suffix, rows are dropped, and a new canonical table is introduced.

  The task description says: "The post-migration questions test whether the agent can notice that previously cached database information no longer applies."
- **Findings (verbatim, conclusion):** "Naive ICL outperforms dedicated memory architectures on most tasks, and even the best system achieves only 25.4% normalized gain over its stateless baseline. Accumulated state frequently hurts rather than helps: memory modules introduce spurious generalizations and stale beliefs".
- **Relevance to ARGUS:** HIGH as an **evaluation harness**. It is the only public benchmark I found with SQL-database memory under a mid-stream schema and value migration. Its migration mixes DDL-visible changes (rename, split) with **semantic changes that no DDL trigger would catch**:
  - a new price column while the old one is kept;
  - partial back-fill;
  - soft deletes.

### 2.8 When Nothing Announces the Change: Derivation-Certificate Memory under Silent Environment Drift (StaleWorld / DCM)
- **Authors:** Dawei Ren, Yan Zhang (SIMIT, CAS). arXiv 2611.40585 (cs.CL), 30 Nov 2026. https://arxiv.org/abs/2611.40585
- **Access:** FULL (arXiv HTML). Some numbers in the abstract were rendered as math and lost, so I report only the numbers that came through as text.
- **Problem:** existing memory maintenance assumes change announces itself. "Across this literature, however, maintenance relies on an explicit change trigger : a new document, a version bump, a typed drift event, or a user correction." Also: "Under silent environment drift , write-time invalidation never fires because no write arrives" (Sec. 1).
- **Method:** each memory note is a "warranted belief" backed by **executable read-only premise certificates** that are verified against the live environment at read time. In DCM-Core (Sec. 5.1) these include **"Relational Lookup and Join Action Targets: ... certifies the join key and resolved target attributes"**, plus a read-time derivation guard and a cost gate that weighs verifying against re-solving. DCM-Auto has an LLM synthesize read-only verifiers. DCM-Repair revises beliefs from live premise diffs.
- **Evaluation:** StaleWorld, built on AppWorld 0.2.0 (SQLite/FastAPI apps), with paired stable and drift arms. All numbers below are from the abstract.
  - Standard retrieval memory suffers a **65.0-point post-drift collapse**. It submits stale answers on **100.0%** of drifted answer episodes where prior memory existed, and commits **143** irreversible wrong-target actions.
  - DCM-Core limits post-drift loss to **10.0 points** at **25.7%** lower cost per success than memoryless re-solving, and rejects 100.0% of invalidated certificates at drift onset.
  - DCM-Repair beats TTL baselines by **+19.0 points** at 40–48% lower cost.
- **Limitations (verbatim fragments, "Limitations"):** "StaleWorld builds on AppWorld 0.2.0's local SQLite/FastAPI microservices". Boundary certificates "are sound under bounded-rank perturbations ... rather than arbitrary adversarial SQL edits".
- **Relevance to ARGUS:** HIGH, and a direct challenge. DCM argues that trigger-based invalidation (what ARGUS does for DDL) cannot catch **silent data drift**. It also shows that per-entry **live re-verification of join premises** works. ARGUS's "memory as testable hypotheses" is conceptually the same idea as DCM's certificates. ARGUS should (a) cite DCM, and (b) say which drift classes are handled by event triggers (DDL) and which by re-testing hypotheses (data and semantic drift). This is not Text-to-SQL: there is no NL→SQL generation over a relational schema.

### 2.9 Invalidation Contracts for Cross-Episode Agent Memory
- **Authors:** Michael Wu, Arquimedes Canedo (Siemens). arXiv 2609.00243, 31 Aug 2026. https://arxiv.org/abs/2609.00243
- **Access:** PARTIAL (abstract, intro, Sec. 6.4 Limitations, Sec. 7 Conclusion).
- **Method:** cached API-error recovery suggestions carry version stamps and cacheability hints. A structured diff on schema reload lets the client evict stale entries. Six protocol levels range from a bare version stamp to row-level diffs and dependency vectors.
- **Evaluation (verbatim, Sec. 7):** "Eviction precision reaches 1.00 at row granularity on every model under the row-level oracle ..., while table-level invalidation over-evicts at 0.25 precision and destroys co-located entries that never drifted." Table-level invalidation drops post-drift first-try rates to 0% on five of seven models.
- **Limitations (verbatim, Sec. 6.4):** "Single-table dependencies. The current protocol (Levels 1–3) tags each suggestion with one source table." Both domains are synthetic APIs.
- **Relevance to ARGUS:** MEDIUM-HIGH, because it is the **strongest quantitative evidence that invalidation granularity matters**: coarse invalidation is "actively harmful". This directly supports ARGUS invalidating only the entries that touch changed objects. It is not Text-to-SQL, though, and it needs a cooperating server to emit the version stamps.

### 2.10 Continual Learning of Domain Knowledge from Human Feedback in Text-to-SQL
- **Authors:** Thomas Cook, Kelly Patel, Sivapriya Vellaichamy, Udari Madhushani Sehwag, Saba Rahimi, Zhen Zeng, Sumitra Ganesh. arXiv 2511.10674, Nov 2025. https://arxiv.org/abs/2511.10674
- **Access:** PARTIAL (abstract and the full Limitations section).
- **Method (abstract):** a learning agent gets natural-language feedback and distills it into structured memory for reuse. The best variant is the "Procedural Agent". Evaluated on BIRD dev.
- **Stated limitation (verbatim, Sec. 6 Limitations):** "Additionally, the dynamic nature of database schemas presents a challenge, as memories based on outdated schema knowledge may become less reliable over time." Also: "We leave the design of memory management to future work."
- **Relevance:** MEDIUM. It explicitly names schema-induced memory staleness as open.

### 2.11 RubikSQL: Lifelong Learning Agentic Knowledge Base as an Industrial NL2SQL System
- **Authors:** Zui Chen, Han Li, Xinhao Zhang, et al. (15 authors, Huawei/Cornell). arXiv 2508.17590 (cs.DB), Aug 2025. The arXiv comment says "to be submitted to VLDB 2026". https://arxiv.org/abs/2508.17590
- **Access:** PARTIAL (problem statement, App. A.1.6 Life-cycle, Sec. 8 Limitations, main results).
- **Method:** a knowledge base in a "Unified Knowledge Format" (UKF), built by database profiling, rule mining and SQL profiling. UKF has **life-cycle fields**:
  - `timefluid`;
  - `last_verified` ("Last verification time");
  - `expiration` ("-1 means never expires");
  - `inactive_mark` ("Marked as deprecated or pending removal").

  The paper describes no procedure that sets these fields when the schema changes.
- **Assumption (verbatim, Sec. 3):** "The database schema and domain knowledge set are generally assumed to remain in-distribution, permitting only gradual, sparse updates."
- **Evaluation:** BIRD Mini-Dev **75.9** (n=1) and **77.3** (n=8) EX; KaggleDBQA **54.1 / 58.9**.
- **Relevance:** MEDIUM. Its schema reserves verification and deprecation fields, but no mechanism drives them. Schema stability is an explicit assumption.

### 2.12 TailorSQL: An NL2SQL System Tailored to Your Query Workload
- **Authors:** Kapil Vaidya, Jialin Ding, Sebastian Kosak, David Kernert, Chuan Lei, Xiao Qin, Abhinav Tripathy, Ramesh Balan, Balakrishnan Narayanaswamy, Tim Kraska. arXiv 2505.23039 (cs.DB), May 2025. https://arxiv.org/abs/2505.23039
- **Access:** PARTIAL (author block, Sec. 3.1 and the abstention-policy passage).
- **Method:** offline mining of historical query logs for hints such as common join paths and obscure column semantics.
- **How it stays current (verbatim, Sec. 3.1):** the offline pipeline "can be retriggered periodically (e.g., every night) so that TailorSQL is up to date with changes in the database schema or query workload patterns." On workload drift it adds "an abstention policy ... based on a multi-armed bandit framework".
- **Relevance:** MEDIUM-HIGH as a **baseline contrast**. It mines join paths from workload, and its staleness strategy is a periodic full rebuild plus abstention. ARGUS's event-triggered, object-scoped invalidation is the incremental alternative. I did not read TailorSQL's headline numbers myself; secondary sources quote "up to 2×" EX.

### 2.13 Semantic Caching for OLAP via LLM-Based Query Canonicalization (Extended Version)
- **Author:** Laurent Bindschaedler. arXiv 2602.19811 (cs.DB), Feb 2026. https://arxiv.org/abs/2602.19811
- **Access:** PARTIAL (abstract, Secs. 6.2 and 6.3).
- **Method:** SQL and NL are canonicalized into an "OLAP Intent Signature". Reuse requires "strict schema validation and confidence-gated NL acceptance".
- **Invalidation (verbatim, Sec. 6.2):** "Our evaluation uses static snapshots, but production systems must link entries to data freshness ... The prototype records snapshot identifiers per entry; entries are invalidated on schema change or when their time window intersects updated partitions. ... Empirical characterization of cache churn under realistic update patterns ... remains future work."
- **Relevance:** MEDIUM. This is a cache that is invalidated on schema change, but it is coarse (any schema change), limited to the star-schema OLAP subset, and **not evaluated**.

### 2.14 SQL Query Engine: A Self-Healing LLM Pipeline for Natural Language to PostgreSQL Translation
- **Author:** Muhammad Adeel Ijaz. arXiv 2604.16511 (cs.DB), Apr 2026. https://arxiv.org/abs/2604.16511
- **Access:** PARTIAL (abstract, Discussion).
- **Relevant passage (verbatim, Discussion):** "if the underlying database schema changes during a session, the cached description becomes stale. The system exposes a schemaDescriptionKey parameter that can be changed to force regeneration, and clearing the Redis key achieves the same effect. An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension."
- **Relevance:** MEDIUM. **ARGUS's PostgreSQL DDL-event mechanism is proposed here as future work and not built.** The cached object is only a schema description, not learned memory.

### 2.15 From Test-Time Scaling to Reusable Memory: Measuring Crystallization in Text-to-SQL
- **Authors:** Jiaqian Wang, Yutao Qi, Wenjin Hou, Yuanxi Che, Muning Wen. arXiv 2608.07213 (cs.CL), Aug 2026. https://arxiv.org/abs/2608.07213
- **Access:** PARTIAL (abstract, Sec. 6 Discussion, Sec. 7, Sec. 8 Conclusion).
- **Findings (abstract):** on BIRD, storing verified corrected queries improves held-out first-attempt accuracy by **4.34 pp**, capturing **44.4%** of the repair headroom. "Database-specific content emerges as the main operating ingredient."
- **Stated open issues (verbatim, Sec. 6):**
  - "Near-duplicate schemas across tenants, moving cards into model weights, forgetting less useful cards, and multi-agent solvers remain untested".
  - "Verification determines what is stored. The cards remain easy to inspect and delete only when an independently reliable check controls storage."
- **Relevance:** MEDIUM. It confirms that database-specific memory is the active ingredient, and that forgetting and verification are open. It does not mention schema change.

### 2.16 Other works (abstract-level or keyword-checked only)

| Work | ID | Access | What I verified | Note for ARGUS |
|---|---|---|---|---|
| Arming Data Agents with Tribal Knowledge (Tk-Boost); Agarwal, Biswal, Zeighami, Cheung, Gonzalez, Parameswaran | 2602.13521 | ABSTRACT + keyword search of HTML | Corrects agent misconceptions using tribal knowledge with structured applicability conditions. | No hits for schema-change, stale or deprecate terms. |
| LPE-SQL; Chu, Wang, Qin | 2411.13244 | ABSTRACT | Expandable "mistake notebook" of correct and wrong examples; continual learning without fine-tuning. | No staleness handling found. |
| Memo-SQL; Yang et al. | 2601.10011 | ABSTRACT | Dynamic memory of successful queries and error-fix pairs; BIRD **68.5%** EX. | — |
| EvoSQL; Zhou et al. | 2607.20489 | PARTIAL | Utility "down-weights stale candidates", but within one question only. Limitations: "The candidate memory is maintained for each input instance and is reset after inference". | "Stale" here means old within a single question, not schema staleness. |
| MERIT, "Learning to Retrieve: Dual-Level Long-Term Memory for Text-to-SQL Agents"; Wang, Kuang, Yu, Yao, He | 2606.00547 | ABSTRACT | RL-learned episode- and turn-level memory retrieval; BIRD-Interact, Spider2-Snow. | — |
| BIRD-History; Zhou, Shi, Yang, Weng, Wu (Findings of EMNLP 2026) | 2608.29345 | PARTIAL (Limitations) | 1,393 tasks over 11 DBs; history-driven retrieval. Limitations: "this assumption may not capture how the expanding retrieval pool and shifting knowledge patterns over time might influence retrieval performance". | Static BIRD dev. |
| MaP-SQL, "Replacing Training with Memory"; Jeong, Yoon, Lee, Hwang (Findings of EMNLP 2026) | 2609.00834 | ABSTRACT | Memories distilled from training data mapping NL to schema elements. | — |
| Persistent Discovery Context; Jalal Mahmud | 2609.02129 | PARTIAL | Stores intent→data-object mappings. Conclusion: "Future work includes interference-aware memory selection, memory aging". | — |
| Beyond the Harness; Gwimm, Eisenach (COLM 2026 Workshop) | 2608.22830 | ABSTRACT | Distills historical query profiles into SQL reference cards; 5,176 production queries. | — |
| RoboPhD; Borthwick, Ash | 2601.01126 | ABSTRACT | Self-evolving agent code; BIRD test **73.67%**. | Evolves code, not memory. |
| RedParrot; Wang et al. | 2604.22758 | ABSTRACT | NL-to-DSL semantic cache over "query skeletons"; 3.6× speedup. | No invalidation in the abstract. |
| ReFoRCE; Deng et al. | 2502.00675 | ABSTRACT + keyword search | Spider 2.0 agent: compression, self-refinement, consensus, column exploration. | No persistent cross-question memory found. |
| Spider 2.0 / Spider-Agent; Lei et al. (ICLR 2025 Oral) | 2411.07763 | ABSTRACT | Benchmark with 632 enterprise workflow problems; Spider-Agent is its baseline agent. | Static databases. |
| MemGPT; Packer et al. | 2310.08560 | ABSTRACT | Virtual context management across memory tiers. | — |
| A-MEM; Xu et al. (NeurIPS 2025 per arXiv comment) | 2502.12110 | ABSTRACT | Zettelkasten-style linked notes with dynamic indexing and linking. | — |
| Mem0; Chhikara et al. | 2504.19413 | PARTIAL | LLM picks ADD/UPDATE/DELETE/NOOP: "DELETE for removal of memories contradicted by new information". | Conflict-driven deletion, not trigger-driven. |
| STALE benchmark; Chao, Bai, Sheng, Li, Sun | 2605.06527 | ABSTRACT | 400 implicit-conflict scenarios, 1,200 queries. | Conversational memory. |
| TEPA; Zhou, Ouyang, Zheng, Xiang | 2608.07429 | ABSTRACT | Revokes keyed precedents on contradicting evidence. Controlled drift: append-only 0.210, no-memory 0.309, **TEPA 0.950**. | — |
| PACMI; Wang et al. | 2610.05732 | ABSTRACT | Provenance graph with typed dependency edges, a four-state validity lattice and cascading invalidation. | Evidence-triggered. |
| When Does a Memory Descendant Need Repair?; Chae et al. | 2611.35443 | ABSTRACT | Dependency-guided repair: provenance-based repair reaches 95–100% of stale state. | — |
| Supersede; Vedant Patel | 2606.27472 | ABSTRACT | LongMemEval knowledge-update subset: full context 92% vs self-maintained memory 77%. | — |
| The Memory Trust Gap; Hu, Ramachandran (NeurIPS 2026 PALM workshop) | 2609.01852 | ABSTRACT | Agents rely on stale evidence; reliance 0.92–1.00 in the Benefit suite. | — |
| SSGM; Lam, Li, Zhang, Zhao | 2603.11768 | ABSTRACT | Conceptual governance: consistency verification and temporal decay before consolidation. | — |
| Same Data, Different Schemas; Kanchinadam, Menachery, Deshpande (aiDM '26 @ SIGMOD) | 2605.25838 | ABSTRACT | Text-to-SQL robustness to equivalent schema variants. | Belongs to area (c). |

**Not checked (time limit):**
- Google Scholar forward citations; I used Semantic Scholar only.
- Full text of PACMI, TEPA and STALE; abstract only.
- TailorSQL's headline numbers.
- The SDAM date discrepancy.
- Post-migration accuracy for Environment-Probing Curation; the Table 1 cells were lost in extraction.

**UNVERIFIED (could not locate or not opened):**
- VAIL, cited in DCM as an executable per-record check: not located by search.
- EvoSchema: seen only as a ResearchGate listing, not opened.
- StructHallu-Drift (ACL Anthology, SURGeLLM 2026): seen in search results only.
- ExpeSQL (VLDB 2026 workshop): seen in search results only.

---

## 3. Closest-to-ARGUS ranking (top 5)

1. **Living Context Graphs (2611.20976).** It infers relationships from data, stores typed, provenance-tagged context with confidence states, and invalidates and re-earns entries. *Missing versus ARGUS:* it has no schema-change detection (invalidation is outcome-triggered only), no object-scoped dependency index, and LLM rather than deterministic inference. It is evaluated on static BIRD databases.
2. **MEM-SQL (2611.18338).** It stores join-key relationships and concept→column mappings per database and reuses them on later questions. Its authors state that it lacks schema drift handling and memory retirement. *Missing:* everything on change handling; static memory.
3. **SDAM (2608.12338).** Its memory is **anchored to table and column identifiers**, with an S_anchor ⊆ S filter at retrieval. *Missing:* change detection, invalidation, re-validation and confidence, plus handling of renames and semantic or data drift. The filter only hides entries whose objects no longer exist.
4. **Environment-Probing Curation (2609.11060), with CL-Bench (2606.05661).** This is the only measured **repair of SQL-agent memory after a schema migration**. *Missing:* the repair is LLM-curated at write time, with no DDL or fingerprint trigger, no object scoping and unstructured lemmas.
5. **DCM / StaleWorld (2611.40585).** Memory carries executable premise certificates, including join keys, that are re-checked against the live DB at read time, which is designed for silent data drift. *Missing:* it is not Text-to-SQL, and it rejects trigger-based maintenance as insufficient. ARGUS should combine both approaches and say so.

Honourable mentions:
- **MIRA**: per-use evidence verification against the DB, under an explicitly static schema and data instance.
- **Invalidation Contracts**: granularity evidence, with row-level eviction precision 1.00 vs 0.25 at table level.
- **TailorSQL**: periodic nightly rebuild as the baseline staleness strategy.

---

## 4. Gap signals

### 4.1 The key question: does any paper invalidate, repair or re-validate stored Text-to-SQL memory when the schema or data semantics change?

**Short answer: partially, and none does it the way ARGUS does.** I found no paper that detects schema change through DDL events or fingerprints and **invalidates only the memory entries that depend on the changed objects** in a Text-to-SQL system, with an evaluation.

The evidence, from closest to farthest:

- **Yes, but by LLM curation rather than change detection.** Environment-Probing Curation (2609.11060) evaluates "repair of previously valid memory" after an "unannounced migration [that] renames tables, splits columns, and introduces soft deletes" (App. B.1). Repair happens when a curator agent chooses to probe; there is no change signal and no dependency scoping.
- **Yes, but on outcomes rather than change.** LCG (2611.20976) withdraws routes after `sql_failed` or `negative_feedback` and lets them be re-earned. Nothing reacts to schema changes, and the evaluation databases are static.
- **Implicitly, by existence filtering.** SDAM (2608.12338) filters out memory units "not aligned with the current schema" (anchors ⊄ S). It does not detect renames, type changes, join-semantics changes or data drift, and it never invalidates or re-validates anything.
- **Re-validation on every use, while assuming nothing changes.** MIRA (2608.06950) checks each retrieved repair item against "bounded observations from the current database" and an optional read-only probe. It assumes "All tuples concern the same database and share its schema and data instance."
- **Periodic full rebuild.** TailorSQL (2505.23039): the offline pipeline "can be retriggered periodically (e.g., every night) so that TailorSQL is up to date with changes in the database schema".
- **Coarse invalidation, proposed but not evaluated.**
  - Semantic OLAP cache (2602.19811): "entries are invalidated on schema change", with an empirical study left as future work.
  - SQL Query Engine (2604.16511): "An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension."
- **Named as open problems:**
  - MEM-SQL: "HARE does not model schema drift ... MEM-SQL is also evaluated with static memory, so how adding, updating and retiring memory affects performance in dynamic settings remains open."
  - Cook et al. (2511.10674): "memories based on outdated schema knowledge may become less reliable over time."
  - RubikSQL assumes the schema remains "in-distribution, permitting only gradual, sparse updates".
- **Outside Text-to-SQL, the general agent-memory literature is active on staleness:** DCM, PACMI, TEPA, Invalidation Contracts, STALE, Supersede and Memory Trust Gap. DCM explicitly argues that **trigger-based maintenance misses silent drift**.

### 4.2 Memory × schema evolution
- Every Text-to-SQL memory system I read is evaluated on **static** databases: MEM-SQL, SDAM, AgentSM, MIRA, LCG, Crystallization, BIRD-History and RubikSQL. Benchmarks that include drift (CL-Bench, StaleWorld) are agent benchmarks, not Text-to-SQL memory papers.
- **Dependency scoping is absent.** No Text-to-SQL memory keeps an inverted index from catalog objects (table, column, FK) to memory entries for change-scoped invalidation. SDAM's anchors and MIRA's structural keys hold the right information but use it only for retrieval. Invalidation Contracts shows that **granularity matters a great deal** (precision 1.00 at row level vs 0.25 at table level, and table-level eviction "destroys co-located entries").
- **No evaluation measures "invalidation precision/recall" for Text-to-SQL memory.** This is an evaluation gap ARGUS could fill: over-invalidation costs efficiency, and under-invalidation costs correctness.

### 4.3 Memory × data drift
- DDL triggers cannot see value-level or semantic drift: new columns that supersede old ones, partial back-fills, soft deletes, re-encoded units (all present in CL-Bench's migration), or the fiscal-year redefinition that MEM-SQL mentions. DCM shows this failure is catastrophic for unverified memory (a 65.0-point post-drift collapse).
- **Implication for ARGUS:** cover both change paths.
  - Event triggers (DDL / pg_notify, fingerprinting) give cheap, exact invalidation of structural dependents.
  - Re-testing hypotheses (re-running each FK hypothesis's evidence query: inclusion ratio, cardinality) handles silent data drift.

  The literature splits into "trigger-only" (Invalidation Contracts, PACMI, semantic cache) and "verify-on-read" (DCM, MIRA, VAIL). No Text-to-SQL work combines the two.

### 4.4 Memory trustworthiness and confidence
- Confidence or validity state is rare in Text-to-SQL memory.
  - With some form of it: LCG (confidence states plus sticky invalidation), RubikSQL (`last_verified`/`inactive_mark` fields with no procedure behind them), and MIRA (per-item activation checks).
  - Without it: MEM-SQL, SDAM and AgentSM ("the answers to these synthetic questions are not evaluated").
- Several papers find that **admission or verification quality controls whether memory helps or hurts**:
  - LCG: with the gate off, held-out accuracy falls to 29/146 from 53/146.
  - Crystallization: "Reliable verification ... produce[s] clear gains".
  - CL-Bench: "memory modules introduce spurious generalizations and stale beliefs".
  - Persistent Discovery Context: memory interference falls below the no-memory baseline.
- **ARGUS's distinguishing points** are deterministic, evidence-backed FK hypotheses with explicit confidence and evidence, as opposed to LLM-judged admission (LCG names its "LLM judge" agreement as unmeasured). This addresses the "generator–judge correlation" limitation LCG itself states.

---

## 5. BibTeX (verified works only; metadata from arXiv abstract pages or the arXiv API)

```bibtex
@misc{wang2026memsql,
  title={MEM-SQL: Memory-Empowered Text-to-SQL},
  author={Wang, Xiaoqi and Pei, Wenqi and Hou, Shizheng and Liu, Yilai and Chen, Han and Li, Boyan and Luo, Yuyu and Du, Hongyang},
  year={2026}, eprint={2611.18338}, archivePrefix={arXiv}, primaryClass={cs.DB}}

@misc{biswal2026agentsm,
  title={AgentSM: Semantic Memory for Agentic Text-to-SQL},
  author={Biswal, Asim and Lei, Chuan and Qin, Xiao and Li, Aodong and Narayanaswamy, Balakrishnan and Kraska, Tim},
  year={2026}, eprint={2601.15709}, archivePrefix={arXiv}, primaryClass={cs.AI}}

@misc{xu2026sdam,
  title={SDAM: Structure-Difference-Aware Memory Evolution for Complex Text-to-SQL},
  author={Xu, Keyan and Wang, Dingzirui and Zhang, Xuanliang and Zhu, Qingfu and Che, Wanxiang},
  year={2026}, eprint={2608.12338}, archivePrefix={arXiv}, primaryClass={cs.CL}}

@misc{liu2026mira,
  title={MIRA: Evidence-Verified Repair Memory for Text-to-SQL Correction},
  author={Liu, Yining and Yang, Chenyu and Li, Boyan and Mao, Rui and Luo, Yuyu},
  year={2026}, eprint={2608.06950}, archivePrefix={arXiv}, primaryClass={cs.DB}}

@misc{agrawal2026lcg,
  title={Living Context Graphs: Continual Semantic Learning for Enterprise Data Reasoning},
  author={Agrawal, Varun and Srivastava, Ayush and Gujar, Eshan and Kumar, Kaushal and Gupta, Ayush},
  year={2026}, eprint={2611.20976}, archivePrefix={arXiv}, primaryClass={cs.CL}}

@misc{suresh2026grounding,
  title={Grounding Agent Memory: Environment-Probing Curation for Enterprise Agents},
  author={Suresh, Susheel and Mak, Hazel and Bhatnagar, Sahil and Methani, Chhaya and Gutierrez Munoz, Alejandro},
  year={2026}, eprint={2609.11060}, archivePrefix={arXiv}, primaryClass={cs.AI}}

@misc{asawa2026clbench,
  title={Continual Learning Bench: Evaluating Frontier AI Systems in Real-World Stateful Environments},
  author={Asawa, Parth and Glaze, Christopher M. and Orlanski, Gabriel and Ramakrishnan, Ramya and Xu, Benji and Biswal, Asim and Chen, Vincent Sunn and Sala, Frederic and Zaharia, Matei and Gonzalez, Joseph E.},
  year={2026}, eprint={2606.05661}, archivePrefix={arXiv}, primaryClass={cs.AI}}

@misc{ren2026staleworld,
  title={When Nothing Announces the Change: Derivation-Certificate Memory under Silent Environment Drift},
  author={Ren, Dawei and Zhang, Yan},
  year={2026}, eprint={2611.40585}, archivePrefix={arXiv}, primaryClass={cs.CL}}

@misc{wu2026invalidation,
  title={Invalidation Contracts for Cross-Episode Agent Memory},
  author={Wu, Michael and Canedo, Arquimedes},
  year={2026}, eprint={2609.00243}, archivePrefix={arXiv}}

@misc{cook2025continual,
  title={Continual Learning of Domain Knowledge from Human Feedback in Text-to-SQL},
  author={Cook, Thomas and Patel, Kelly and Vellaichamy, Sivapriya and Sehwag, Udari Madhushani and Rahimi, Saba and Zeng, Zhen and Ganesh, Sumitra},
  year={2025}, eprint={2511.10674}, archivePrefix={arXiv}}

@misc{chen2025rubiksql,
  title={RubikSQL: Lifelong Learning Agentic Knowledge Base as an Industrial NL2SQL System},
  author={Chen, Zui and Li, Han and Zhang, Xinhao and Chen, Xiaoyu and Dong, Chunyin and Wang, Yifeng and Cai, Xin and Zhang, Su and Li, Ziqi and Ding, Chi and Li, Jinxu and Wang, Shuai and Zhao, Dousheng and Gao, Sanhai and Liu, Guangyi},
  year={2025}, eprint={2508.17590}, archivePrefix={arXiv}, primaryClass={cs.DB}}

@misc{vaidya2025tailorsql,
  title={TailorSQL: An NL2SQL System Tailored to Your Query Workload},
  author={Vaidya, Kapil and Ding, Jialin and Kosak, Sebastian and Kernert, David and Lei, Chuan and Qin, Xiao and Tripathy, Abhinav and Balan, Ramesh and Narayanaswamy, Balakrishnan and Kraska, Tim},
  year={2025}, eprint={2505.23039}, archivePrefix={arXiv}, primaryClass={cs.DB}}

@misc{bindschaedler2026olapcache,
  title={Semantic Caching for OLAP via LLM-Based Query Canonicalization (Extended Version)},
  author={Bindschaedler, Laurent},
  year={2026}, eprint={2602.19811}, archivePrefix={arXiv}, primaryClass={cs.DB}}

@misc{ijaz2026sqlqueryengine,
  title={SQL Query Engine: A Self-Healing LLM Pipeline for Natural Language to PostgreSQL Translation},
  author={Ijaz, Muhammad Adeel},
  year={2026}, eprint={2604.16511}, archivePrefix={arXiv}, primaryClass={cs.DB}}

@misc{wang2026crystallization,
  title={From Test-Time Scaling to Reusable Memory: Measuring Crystallization in Text-to-SQL},
  author={Wang, Jiaqian and Qi, Yutao and Hou, Wenjin and Che, Yuanxi and Wen, Muning},
  year={2026}, eprint={2608.07213}, archivePrefix={arXiv}, primaryClass={cs.CL}}

@misc{agarwal2026tkboost,
  title={Arming Data Agents with Tribal Knowledge},
  author={Agarwal, Shubham and Biswal, Asim and Zeighami, Sepanta and Cheung, Alvin and Gonzalez, Joseph and Parameswaran, Aditya G.},
  year={2026}, eprint={2602.13521}, archivePrefix={arXiv}}

@misc{zhou2026evosql,
  title={EvoSQL: Memory-Augmented Critic-Generator Co-Evolution for Text-to-SQL},
  author={Zhou, Jiawei and Wang, Jianwei and Zhou, Chenyu and Shi, Chaojian and Dong, Ming and Wang, Kai},
  year={2026}, eprint={2607.20489}, archivePrefix={arXiv}, primaryClass={cs.AI}}

@misc{wang2026pacmi,
  title={PACMI: Provenance-Aware Cascading Memory Invalidation for Long-Term LLM Agents},
  author={Wang, Yiqi and Liu, Jiaqi and Zhang, Jiaqi and Wu, Zhangkai and Duan, Yiqun and Zheng, Mingkai and Cai, Taotao},
  year={2026}, eprint={2610.05732}, archivePrefix={arXiv}}

@misc{zhou2026tepa,
  title={TEPA: Revoking Stale Memories for Conflict-Robust Language Agents},
  author={Zhou, Yan and Ouyang, Yue and Zheng, Kaiyang and Xiang, Suncheng},
  year={2026}, eprint={2608.07429}, archivePrefix={arXiv}, primaryClass={cs.AI}}

@misc{chao2026stale,
  title={STALE: Can LLM Agents Know When Their Memories Are No Longer Valid?},
  author={Chao, Hanxiang and Bai, Yihan and Sheng, Rui and Li, Tianle and Sun, Yushi},
  year={2026}, eprint={2605.06527}, archivePrefix={arXiv}, primaryClass={cs.CL}}

@misc{chu2024lpesql,
  title={Leveraging Prior Experience: An Expandable Auxiliary Knowledge Base for Text-to-SQL},
  author={Chu, Zhibo and Wang, Zichong and Qin, Qitao},
  year={2024}, eprint={2411.13244}, archivePrefix={arXiv}}

@misc{deng2025reforce,
  title={ReFoRCE: A Text-to-SQL Agent with Self-Refinement, Consensus Enforcement, and Column Exploration},
  author={Deng, Minghang and Ramachandran, Ashwin and Xu, Canwen and Hu, Lanxiang and Yao, Zhewei and Datta, Anupam and Zhang, Hao},
  year={2025}, eprint={2502.00675}, archivePrefix={arXiv}}

@inproceedings{lei2025spider2,
  title={Spider 2.0: Evaluating Language Models on Real-World Enterprise Text-to-SQL Workflows},
  author={Lei, Fangyu and Chen, Jixuan and Ye, Yuxiao and Cao, Ruisheng and Shin, Dongchan and Su, Hongjin and Suo, Zhaoqing and Gao, Hongcheng and Hu, Wenjing and Yin, Pengcheng and Zhong, Victor and Xiong, Caiming and Sun, Ruoxi and Liu, Qian and Wang, Sida and Yu, Tao},
  booktitle={ICLR}, year={2025}, note={arXiv:2411.07763}}

@misc{packer2023memgpt,
  title={MemGPT: Towards LLMs as Operating Systems},
  author={Packer, Charles and Wooders, Sarah and Lin, Kevin and Fang, Vivian and Patil, Shishir G. and Stoica, Ion and Gonzalez, Joseph E.},
  year={2023}, eprint={2310.08560}, archivePrefix={arXiv}}

@inproceedings{xu2025amem,
  title={A-MEM: Agentic Memory for LLM Agents},
  author={Xu, Wujiang and Liang, Zujie and Mei, Kai and Gao, Hang and Tan, Juntao and Zhang, Yongfeng},
  booktitle={NeurIPS}, year={2025}, note={arXiv:2502.12110}}

@misc{chhikara2025mem0,
  title={Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory},
  author={Chhikara, Prateek and Khant, Dev and Aryan, Saket and Singh, Taranjeet and Yadav, Deshraj},
  year={2025}, eprint={2504.19413}, archivePrefix={arXiv}}
```

---

## 6. Queries log

| # | Query / request | Where | What it turned up |
|---|---|---|---|
| 1 | arxiv.org/abs/2611.18338 | WebFetch | MEM-SQL verified (title, authors, 13 Nov 2026) |
| 2 | arxiv.org/abs/2601.15709 | WebFetch | AgentSM verified |
| 3 | arxiv.org/abs/2608.12338 | WebFetch | SDAM verified; date stamp "3 Jun 2026" conflicts with the 2608 ID |
| 4 | arxiv.org/abs/2608.06950 | WebFetch | MIRA verified |
| 5 | arxiv.org/html/2611.18338 | WebFetch | MEM-SQL full text; schema-drift limitation quote confirmed |
| 6 | arxiv.org/html/2608.12338 (×2) | WebFetch | SDAM full text; schema anchor, S_anchor ⊆ S filter, additive updates |
| 7 | arxiv.org/html/2601.15709 | WebFetch | AgentSM full text |
| 8 | arxiv.org/html/2608.06950(v1) | WebFetch (timeout / blocked) → curl | MIRA full text; static schema and data assumption quoted |
| 9 | api.semanticscholar.org …/arXiv:{2611.18338, 2608.12338, 2601.15709, 2608.06950}/citations | curl (429 retries) | AgentSM: 17 citers (LCG, MEM-SQL, Persistent Discovery Context, Crystallization, MOSS, SSGM, …). SDAM and MIRA: only MEM-SQL. MEM-SQL: 0 |
| 10 | arxiv.org/abs/{2611.20976, 2609.02129, 2608.07213, 2603.11768} | WebFetch | LCG, Persistent Discovery Context, Crystallization, SSGM abstracts |
| 11 | arxiv.org/html/{2611.20976, 2608.07213, 2609.02129}v1 | curl | LCG full text; Crystallization and Discovery Context partial |
| 12 | "text-to-SQL memory schema evolution invalidation stale examples" | WebSearch (extended) | SDAM, EvoSQL, Crystallization, practitioner blog; no direct hit |
| 13 | "semantic cache NL2SQL LLM query cache invalidation schema change" | WebSearch (extended) | OLAP semantic cache (2602.19811), SQL Query Engine (2604.16511), RedParrot, GitHub PR on schema-versioned cache |
| 14 | "continual learning text-to-SQL lifelong arXiv" | WebSearch | 2211.11226 (AAAI'23), LECSP 2412.07246, Cook et al. 2511.10674, LPE-SQL 2411.13244, LCG |
| 15 | "LLM agent memory outdated stale memory conflict update benchmark 2025 2026 arXiv" | WebSearch (extended) | STALE, Supersede, Memory Trust Gap, TEPA, StateAuditor, **StaleWorld/DCM (2611.40585)** |
| 16 | arxiv.org/html/{2611.40585, 2602.19811, 2607.20489, 2604.16511, 2605.06527, 2608.07429} | curl | DCM full; others partial |
| 17 | export.arxiv.org API id_list (14 IDs: RubikSQL, Tk-Boost, Cook, LPE-SQL, ReFoRCE, Spider 2.0, MemGPT, A-MEM, Mem0, eTAMP, MOSS, Memory Trust Gap, Supersede, StateAuditor) | curl | Metadata and abstracts verified |
| 18 | arxiv.org/html/{2508.17590, 2602.13521, 2511.10674, 2411.13244, 2502.00675}; keyword grep (schema change / evolv / stale / outdated / deprecat / invalidat / Limitation) | curl + grep | Cook "outdated schema knowledge" quote; RubikSQL life-cycle fields and assumption; nothing in Tk-Boost, LPE-SQL or ReFoRCE |
| 19 | "\"schema drift\" OR \"schema evolution\" text-to-SQL benchmark LLM 2026" | WebSearch (extended) | StructHallu-Drift, EvoSchema (ResearchGate), Same Data Different Schemas, TIDE-Bench |
| 20 | "VAIL agent memory executable live-environment check \"retrieval authorizes inspection, not use\"" | WebSearch | VAIL not located; found Environment-Probing Curation (2609.11060) |
| 21 | "self-evolving text-to-SQL agent experience memory 2026 arXiv skill library database agent" | WebSearch | RoboPhD, MERIT (2606.00547), ExpeSQL, AutoSkill |
| 22 | "PACMI provenance memory invalidation LLM agent arXiv" | WebSearch | PACMI (2610.05732), Invalidation Contracts (2609.00243), Memory Descendant Repair (2611.35443) |
| 23 | export.arxiv.org API (2610.05732, 2609.00243, 2611.35443, 2606.00547, 2609.11060, 2601.01126, 2605.25838) | curl | Metadata and abstracts |
| 24 | arxiv.org/html/{2609.11060, 2609.00243, 2610.05732} | curl | Environment-Probing and Invalidation Contracts partial; PACMI downloaded but not read (abstract only) |
| 25 | arxiv.org/html/2606.05661 (CL-Bench; found via a reference in 2609.11060) | curl | CL-Bench DB-exploration schema_drift migration details |
| 26 | Semantic Scholar: references of MEM-SQL and SDAM; citations of LCG and DCM | curl | MEM-SQL refs → BIRD-History, MaP-SQL, Memo-SQL, MERIT, SimpleMem, MemOS, GPT Semantic Cache. SDAM refs → ACE, ExpeL, KB construction. LCG and DCM: 0 citers yet |
| 27 | export.arxiv.org API (2608.29345, 2609.00834, 2601.10011, 2510.26495) + arxiv.org/html/2608.29345 | curl | BIRD-History limitations; MaP-SQL, Memo-SQL, DySQL-Bench abstracts |
| 28 | arxiv.org/html/2504.19413 | curl | Mem0 ADD/UPDATE/DELETE/NOOP confirmed |
| 29 | "TailorSQL query workload history text-to-SQL Vaidya 2025" + arxiv.org/html/2505.23039v1 | WebSearch + curl | TailorSQL periodic rebuild and bandit abstention quotes verified |
| 30 | export.arxiv.org API (2608.22830, 2604.22758, 2603.11768) | curl | Beyond the Harness, RedParrot, SSGM abstracts |
