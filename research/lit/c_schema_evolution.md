# (c) Schema evolution, schema drift, and Text-to-SQL robustness to schema and data change

Compiled 2026-12-10 for the ARGUS research-gap study. ARGUS = Text-to-SQL over undocumented, evolving relational DBs; deterministic undeclared-FK inference; findings stored as hypotheses in persistent memory; drift detection (PostgreSQL DDL event trigger -> pg_notify; SQLite metadata fingerprinting); invalidation of only those memory entries touching changed tables/columns.

Access-level legend:
- **FULL** = full PDF/HTML text obtained and read (key sections grepped and read in context; numbers copied from the text).
- **PARTIAL** = full text obtained, but only abstract + targeted sections read.
- **ABSTRACT** = abstract / metadata only.
- **UNVERIFIED** = could not locate or could not open.

All arXiv PDFs were fetched from arxiv.org/pdf/<id> and converted with pdftotext. Quotes are verbatim from that text, except that line breaks and hyphenation have been normalised.

---

## 1. Seed verification

| Seed (as supplied) | Verified? | Real identifiers | Notes |
|---|---|---|---|
| EvoSchema, "VLDB 2025, arXiv 2603.10697" | **YES, both IDs correct** | PVLDB **18(10): 3655-3668, 2025**, doi:10.14778/3748191.3748222; arXiv:**2603.10697** (v1 posted 11 Mar 2026, cs.DB) | The arXiv posting came *after* the PVLDB publication; the arXiv PDF carries the PVLDB reference block. Authors: Tianshu Zhang, Kun Qian, Siddhartha Sahai, Yuan Tian, Shaddy Garg, Huan Sun, Yunyao Li. FULL. |
| EvoAgent-SQL, doi 10.3390/sym18050792 | **YES** | *Symmetry* (MDPI) **18(5): 792**, published 6 May 2026 | Title: "EvoAgent-SQL: An Evolutionary Multi-Agent Text2SQL Framework Integrating User Feedback and Reflective Adaptation". Authors: Bin He, Yanshu Du, Hao Meng, Shengbing Tang, Ting Zhang, Longfei Song. **Not a schema-evolution paper**: "evolution" means the system improving itself from user feedback. FULL (HTML). |
| DriftBench, "PVLDB vol 19" | **YES, but it is not about Text-to-SQL** | PVLDB **19(8): 1818-1825, 2026**, doi:10.14778/3811243.3811254, title **"Toward Drift-Aware Database Benchmarking"** (Guanli Liu, Renata Borovica-Gajic). Preprint: arXiv:2510.10858, "DriftBench: Defining and Generating Data and Query Workload Drift for Benchmarking" (Oct 2025) | It is a vision/framework paper on data and workload drift for DB components (cardinality estimation, learned indexes). It does not cover NL interfaces. FULL (PVLDB PDF). |

---

## 2. Papers

Grouped as follows: **A** = Text-to-SQL schema-change robustness; **B** = LLM/Text-to-SQL memory and knowledge under change (closest to the ARGUS mechanism); **C** = benchmarks with drift or time; **D** = DB-side drift and classic schema evolution; **E** = classic robustness benchmarks (background).

### A. Text-to-SQL robustness to schema change

#### A1. EvoSchema: Towards Text-to-SQL Robustness Against Schema Evolution
- **Authors:** Tianshu Zhang (OSU), Kun Qian, Siddhartha Sahai, Shaddy Garg, Yunyao Li (Adobe), Yuan Tian (Purdue), Huan Sun (OSU)
- **Venue:** PVLDB 18(10):3655-3668, 2025; arXiv:2603.10697. Links: https://www.vldb.org/pvldb/vol18/p3655-zhang.pdf, https://arxiv.org/abs/2603.10697, code: github.com/zhangtianshu/EvoSchema
- **Access:** FULL
- **Problem:** Text-to-SQL models trained on static schemas degrade when the schema evolves, and retraining after every change is costly. Sec. 3.2 frames schema evolution as distribution shift in nomenclature, data granularity, table/column relations and schema complexity.
- **Method:** A taxonomy of **10 perturbation types**. Column level: add, remove, rename, split, merge. Table level: add, remove, rename, split, merge. There are also two out-of-scope cases (removing columns or tables used by the gold SQL), where the gold answer is an abstention. Data is built from BIRD: the NLQ is fixed while the schema and gold SQL are rewritten, using GPT-3.5/GPT-4/Claude 3.5 plus heuristics and human review of the evaluation set. Training augments each (NLQ, schema, SQL) with alternative schema/SQL pairs for the same question.
- **Assumptions:** Each perturbation is a single, independent, offline transformation of a BIRD DB. The model is retrained or fine-tuned to be robust. Nothing is detected at runtime. The evolved schema is fully given to the model.
- **Evaluation:** BIRD seed (train 9,426; eval 1,534; EX subset 1,068). Models: Code Llama-7B, Mistral-7B, Llama 3-8B, SQLCoder-7B (fine-tuned with and without perturbations); GPT-3.5 and GPT-4 (evaluation only); baselines GPT-4 ICL and CHESS. Headline numbers:
  - Table 3 macro Table-F1, without -> with perturbation training: Code Llama 83.10->88.08; Mistral 82.10->88.12; Llama 3 81.77->86.75; SQLCoder 83.20->88.03. GPT-4 is 86.68.
  - Table 5 macro EX: Code Llama 52->56; Mistral 51->56; Llama 3 49->51; SQLCoder 52->58. GPT-3.5 is 44, GPT-4 is 49.
  - Per-type: "Add tables" up to +33 Table-F1 (Llama 3 55.11->88.51) and +19 EX; split columns up to +24 EX.
  - Table-level changes hurt much more than column-level changes.
- **Limitations (verbatim):**
  - Sec. 3.6: "LLM-generated split and merge tables include around 30% low-quality data".
  - Sec. 6.4: "the model still has a 16% chance to make a prediction even when there should not be an SQL".
  - The paper has no future-work section; the conclusion only summarises.
- **Relevance to ARGUS:** This is the canonical reference for *the problem*: it quantifies how much schema change hurts Text-to-SQL. Its answer is training-time robustness, so it does not detect change and has no memory or knowledge to repair. ARGUS's change taxonomy (column/table add, drop, rename) can reuse EvoSchema's 10 types as a vocabulary and test generator.

#### A2. Same Data, Different Schemas: Robustness of LLM-based Text-to-SQL
- **Authors:** Nitin Kanchinadam, Aditya Menachery, Amol Deshpande (UMD)
- **Venue:** aiDM '26 workshop (with SIGMOD 2026), doi:10.1145/3814940.3815329; arXiv:2605.25838. Code: github.com/umddb/text2sql-equivalent-schemas
- **Access:** FULL
- **Problem:** Are LLMs consistent across conceptually equivalent relational schemas produced from one E/R model?
- **Method:** Vary the E/R-to-relational "shredding" choices: STI/CTI/concrete inheritance, nested vs normalised multi-valued attributes, and FK vs junction-table encodings. Ten schema variants are generated for a social-media domain, plus a retail domain. Questions and data stay fixed. Agreement is measured by comparing query results pairwise across schemas.
- **Assumptions:** The schemas are perfectly equivalent and static. There is no gold SQL; execution agreement is used as a lower bound on inconsistency.
- **Evaluation:** Gemini 3 / 3.1 Pro, ChatGPT 5.2 / 5.4, DeepSeek, Claude Sonnet 4.6 / Opus 4.7. Mean off-diagonal agreement:
  - Media: 81.6% (Gemini), 43.62% (GPT), 33.85% (DeepSeek), 67.8% (Claude).
  - Retail: 88.7%, 69.33%, 47.4%, 82.2%.
  - With the E/R context added, about 10% disagreement remains.
- **Limitations (Sec. 4, verbatim):** "real-world schema evolution is often messier, involving partial overlap, added or removed attributes, and drifting semantics."
- **Relevance:** Supports the claim that knowledge an LLM derives about one physical schema does not transfer across structural change. This motivates *invalidating* rather than reusing it. No drift detection and no memory.

#### A3. The Case for Text-to-SQL Friendly Logical Database Design
- **Authors / venue:** Shi Heng Zhang, Zhengjie Miao (SFU), Jiannan Wang (Tsinghua). arXiv:2606.03145 (Jun 2026). **PARTIAL.**
- **Problem / Method:** Design the schema to be LLM-friendly using three semantics-preserving transformations: abstraction (views), partitioning, and renaming.
- **Evaluation:** BIRD-Union and Spider-Union; "gains of up to 4.2% in execution accuracy" (abstract).
- **Relevance:** The inverse of ARGUS. It changes the schema deliberately and does not handle drift. Useful as a citation that "most existing work treats the database schema as a fixed input" (Sec. 1).

#### A4. Exploring Database Normalization Effects on SQL Generation
- **Authors / venue:** Ryosuke Kohita (CyberAgent), CIKM 2025; arXiv:2510.01989. **ABSTRACT** (via search result; PDF not read).
- **Content:** Eight LLMs evaluated across normalisation levels.
- **Relevance:** Background only.

#### A5. Evaluating the Data Model Robustness of Text-to-SQL Systems Based on Real User Queries (FootballDB)
- **Authors / venue:** Jonathan Fürst, Catherine Kosten, Farhad Nooralahzadeh, Yi Zhang, Kurt Stockinger. arXiv:2402.08349; listed as EDBT 2025 in EvoSchema's reference list (venue not re-verified). **ABSTRACT + intro.**
- **Content:** Three data models over one football DB. About 6K real questions were collected during a 9-month FIFA World Cup 2022 deployment.
- **Relevance:** Real deployment evidence that data-model choice matters. It compares static alternatives, not evolution over time.

#### A6. LLM NL2SQL Robustness: Surface Noise vs. Linguistic Variation in Traditional and Agentic Settings
- **Authors / venue:** Lifu Tu, Rongguang Wang, Tao Sheng, Sujjith Ravi, Dan Roth (Oracle AI). arXiv:2603.17017. **PARTIAL.**
- **Content:** About 10 NLQ perturbations plus "database updates involving the addition of extra databases" (Sec. 2.2). Adding unrelated DBs lowers EX, and similarity-based DB selection suffers more than random selection.
- **Relevance:** Its "database update" is DB clutter, not schema or value drift. Despite the abstract's claim that DBs are "continuously evolving", there is no temporal evolution in the setup.

#### A7. Credit Without Context: Rethinking Execution Accuracy in Retrieval-Augmented Text-to-SQL
- **Authors / venue:** Arjun Rao, Nishant Gopinath (SAP). arXiv:2612.11688 (7 Dec 2026). **ABSTRACT + related work.**
- **Content:** On a BIRD copy with opaque table/DB names and remapped identifier keys, public EX overstates the copy's EX by 10.0 points (Claude Sonnet 5.5) and 2.9 points (GPT-5.4).
- **Relevance:** The newest work in this citation chain. It shows that models lean on memorised names and key values, so a rename or re-key breaks them silently. That supports ARGUS's need to invalidate on rename.

### B. LLM / Text-to-SQL memory and knowledge under change (closest to the ARGUS mechanism)

#### B1. Invalidation Contracts for Cross-Episode Agent Memory  **(closest mechanism, but not Text-to-SQL)**
- **Authors:** Michael Wu (South Dakota State), Arquimedes Canedo (Siemens)
- **Venue:** arXiv:2609.00243 (31 Aug 2026). Code: github.com/arquicanedo/self-reflective-apis
- **Access:** FULL
- **Problem:** LLM agents cache recovery fixes learned from API errors. "Server-side data drift turns those cached fixes into silent failures". Re-deriving every episode throws the savings away.
- **Method:** A protocol layer: every recovery suggestion carries a version stamp and a cacheability hint, and schema reloads emit a structured diff. There are six levels, from a bare stamp through row-level diffs and dependency vectors up to a derivation graph. A `rules_version` hash enables "eager detection of rule drift on the success path".
- **Assumptions:** The *server* is honest and owns freshness (it signals changes). Domains are synthetic. Drift is in reference-table *rows* and rules, not DDL.
- **Evaluation:**
  - Two domains (Acme billing over Stripe; recipes), 7 models, 3 serving paths, about 9,400 episodes.
  - Payments stream: 36 episodes. A breaking code-table rotation happens after episode 11 and a benign version bump after episode 23.
  - Row-level invalidation raises compliance by 0 to 66.7 pp and recovers 29-33% of baseline token cost on 4 of 7 models.
  - "table-level invalidation destroys co-located entries and drops post-drift first-try rates to 0% on five of seven".
  - Eviction precision is 1.00 at row granularity versus 0.25 at table level. The contract adds 15% to payload.
- **Limitations (Sec. 6.4, verbatim):** "We do not know how the contract transfers to production APIs where the schema is larger, drift is organic, and the reflective layer must be retrofitted." Also: "The current protocol (Levels 1-3) tags each suggestion with one source table."
- **Future work (Sec. 6.5, verbatim):** "The server can emit derivation edges that link each cached suggestion to the schema columns it depends on. The client caches the subgraph and walks edges on invalidation rather than evicting all entries from the affected table." Also: "In a production setting, the drift driver becomes the production drift engine (schema migrations, configuration changes)."
- **Relevance:** This is the strongest empirical support for ARGUS's *fine-grained* invalidation. Table-level eviction is shown to be actively harmful. Its proposed future work, column-level dependency edges, is close to what ARGUS does. Differences:
  - The setting is API agents, not NL->SQL.
  - Freshness signals come from a cooperating server, whereas ARGUS observes the DB catalog itself (DDL trigger or fingerprint).
  - It handles no DDL.

#### B2. Living Context Graphs: Continual Semantic Learning for Enterprise Data Reasoning
- **Authors / venue:** Varun Agrawal, Ayush Srivastava, Eshan Gujar, et al. (Genloop). arXiv:2611.20976 (16 Nov 2026). Code: github.com/varunagrawal2002/Living-Context-Graph. **FULL** (method, setup, limitations).
- **Problem:** Business semantics are missing from schemas. Hand-built semantic layers "tend to become stale".
- **Method:**
  - A semantic store and concept graph are bootstrapped from the warehouse (including "inferred relationships") and revised from verified use.
  - An LLM-judged admission gate decides what is learned.
  - The graph invalidation loop works as follows: "A failed execution marks every keyword and concept node that supplied the failing context sql_failed". Invalidated nodes are withdrawn from serving but kept, and can be revived.
  - A freshness test makes the graph authoritative only if nothing in the resolved neighbourhood postdates the oldest keyword's last touch.
- **Assumptions:** The DBs are static (three BIRD dev DBs). Invalidation is *outcome-driven* (failure or negative feedback), not driven by detected schema or data change.
- **Evaluation:**
  - Data: card_games, toxicology, thrombosis_prediction; 499 questions (353 learning history / 146 held-out).
  - On held-out questions, curated BIRD hints reach 38/146 (26.0%); the self-written knowledge base reaches 53 (36.3%), +10.3 points.
  - Backward transfer pooled -2.3 points.
- **Limitations (verbatim):** "Learning relies on verified correct SQL via answer matching, providing stronger supervision than the passive 'no-complaint' feedback typical of real-world deployments." No schema-change experiments.
- **Relevance:** The nearest *Text-to-SQL* system with persistent learned knowledge plus invalidation, including inferred relationships. It differs from ARGUS in the trigger: failure-gated rather than change-detected. Invalidation in B1 found that failure-gated detection misses stale entries that stop producing errors ("A cached family that stops producing errors stops being observable", Sec. 6.3). That critique applies directly to LCG.

#### B3. SQL Query Engine: A Self-Healing LLM Pipeline for Natural Language to PostgreSQL Translation
- **Authors / venue:** Muhammad Adeel Ijaz. arXiv:2604.16511 (technical report, Apr 2026). **PARTIAL** (abstract, limitations, future work).
- **Method:** Schema introspection, then LLM SQL generation, then execution with an SQLSTATE-driven repair loop. The schema description is cached per session in Redis.
- **Evaluation:** Up to +9.3 pp from self-healing (Llama 4 Scout 17B, 57.3%) on 75 synthetic questions. On BIRD-on-PostgreSQL (437 questions), 49.0% EX (GPT-OSS-120B), +4.6 pp from self-healing.
- **Limitations (Sec. 8.6, verbatim):** "if the underlying database schema changes during a session, the cached description becomes stale." Also: "An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension."
- **Future work (verbatim):** "integrating automatic schema change detection".
- **Relevance:** **Direct gap evidence.** The PostgreSQL DDL-event invalidation that ARGUS implements is named here as unimplemented future work.

#### B4. SDAM: Structure-Difference-Aware Memory Evolution for Complex Text-to-SQL
- **Authors / venue:** Keyan Xu, Dingzirui Wang, Xuanliang Zhang, Qingfu Zhu, Wanxiang Che (HIT). arXiv:2608.12338 (Jun 2026). **FULL.**
- **Method:** A "Schema-Grounded Memory Evolution Mechanism ... explicitly binds memory units to specific database tables and columns" (schema anchors). An LLM verifier rejects knowledge that references tables or columns absent from the schema.
- **Evaluation:** BIRD-dev 70.2% EX (Qwen3-Coder-30B-A3B), +2.0 over Alpha-SQL; Spider-test 88.0%. Removing the schema anchor costs -1.76.
- **Limitations (verbatim):** "because the Schema-Grounded Memory Evolution Mechanism explicitly binds memory units to specific database schemas, the generalization and transferability of these localized, structured memories to completely unseen databases ... remains an open challenge". Schema change over time is not discussed.
- **Relevance:** Provides the *addressing scheme* (memory keyed to table/column) that targeted invalidation needs, but never uses it for invalidation.

#### B5. MEM-SQL: Memory-Empowered Text-to-SQL (HARE benchmark)
- **Authors / venue:** Xiaoqi Wang, Wenqi Pei, Shizheng Hou, Yilai Liu, Han Chen, Boyan Li, Yuyu Luo, Hongyang Du. arXiv:2611.18338 (Nov 2026). **PARTIAL.**
- **Method / Evaluation:** Stores templates, SQL blocks, and concept->schema mappings. HARE has 1,600 requests. Mean EX rises from 37.1% to 50.0%, with 76.6% fewer tokens.
- **Limitations (Sec. 7, verbatim):** "HARE does not model schema drift, which is common in enterprise databases. A concept's definition can change, for example, the month a fiscal year starts. Future work could add such changes to test whether memory systems adapt. MEM-SQL is also evaluated with static memory, so how adding, updating and retiring memory affects performance in dynamic settings remains open."
- **Relevance:** **Direct gap evidence**, citing schema drift and memory retirement as open problems in late 2026.

#### B6. Continual Learning of Domain Knowledge from Human Feedback in Text-to-SQL
- **Authors / venue:** Thomas Cook, Kelly Patel, Sivapriya Vellaichamy, Udari Madhushani Sehwag, Saba Rahimi, Zhen Zeng, Sumitra Ganesh (JPMorganChase). arXiv:2511.10674 (v2, Nov 2025). **PARTIAL.**
- **Method:** Knowledge distilled from human feedback goes into structured memory; the "Procedural Agent" is the best variant. Evaluated on BIRD dev.
- **Limitations (Sec. 6, verbatim):** "the dynamic nature of database schemas presents a challenge, as memories based on outdated schema knowledge may become less reliable over time."
- **Relevance:** Gap evidence: memory staleness under schema change is acknowledged and left unaddressed.

#### B7. EvoAgent-SQL (seed; see Sec. 1)
- **Access:** FULL (HTML).
- **Method:** Schema Grounding, Execution, and Reflection agents. Memory holds user-verified schema mappings and corrections. A batch is rolled back if "validation accuracy on the held-out replay set decreases".
- **Evaluation:** Proprietary education warehouse: 157 tables, 2,059 schema elements, 1,487 questions. Qwen-Plus EX 89.8 -> 91.8 over three cycles.
- **Schema change:** Mentioned only as motivation ("static architectures struggle with dynamically evolving database schemas", Introduction).
- **Future work (Sec. 5, verbatim):** "extend EvoAgent-SQL to cross-institutional schema heterogeneity with explicit schema mapping and ontology alignment".
- **Relevance:** Has persistent schema-mapping memory but no invalidation tied to schema change.

#### B8. AgentSM: Semantic Memory for Agentic Text-to-SQL
- **Authors / venue:** Biswal, Lei, Qin, Li, Narayanaswamy, Kraska. arXiv:2601.15709. **ABSTRACT + keyword scan.**
- **Content:** 44.8% EX on Spider 2.0-Lite; 25% fewer tokens. The full text has no hits for schema change, staleness, or invalidation.
- **Relevance:** Memory without any change handling.

#### B9. Adjacent agent-memory staleness work (not DB-specific; ABSTRACT/PARTIAL)
- **STALE** (Chao et al., arXiv:2605.06527): 400 implicit-conflict scenarios; the best model reaches 55.2%. Personal-assistant memory.
- **When Evidence Changes** (Wenhui Chu, arXiv:2610.03902): revocation and replacement of clinical documents. "local repair uses 5-10x fewer revision tokens than rebuilding, yet every memory pipeline costs at least twice full re-reading". This is the strongest counter-argument to maintaining memory at all. **ARGUS should cite it and argue the cost case** (DB re-introspection plus FK inference is expensive, unlike re-reading short records).
- **Fresh Memory, Stale Plans / PlanFence** (Chen, Wang, Brinton; arXiv:2609.03340): "derivation currency". A plan is checked against the versions of the inputs it was derived from.
- **Memory for Autonomous LLM Agents** survey (Pengfei Du, arXiv:2603.07670), verbatim: "A practical hazard unique to this setting is schema drift ... Version tracking and schema validation on stored tool-use records are essential but rarely implemented."
- **Relevance:** These supply the vocabulary (derivation currency, eviction precision, repair vs re-read) to position ARGUS. None of them covers relational schema or DDL.

### C. Benchmarks with drift or time

#### C1. SynthCorp: A Platform for Creating Benchmarks for Data Agents
- **Authors / venue:** Jiani Zhang, Manav Garg, Eugenie Lai, Cheng Zhen, Eva Sharma, Yang Pan, Yaming Lin, Alon Halevy (Google). arXiv:2611.14765 (Nov 2026). **PARTIAL** (abstract, Secs. 3.1-3.3, task generation, conclusion).
- **Method:** Business events on a *virtual calendar*. Disruption events include "upgrading a schema" and "migrating a pipeline". Schema drift is one of five complexity dimensions, e.g. "UpgradeMenuEvent freezes the snapshot and adds milk_choice to the authoritative table", "an unbackfilled column launch, rekeyed migration, or versioned cutover". A simulation log records every schema change, and gold programs are derived from it.
- **Evaluation:** 7 data estates (up to 1K tables), 256 tasks across 5 domains.
- **Key point for Q2:** Tasks are generated over the *final materialised* data estate. The evaluated agent never sees a sequence of changes interleaved with questions; the drift is history baked into one snapshot. The task example mentions an "August 26 event overwrites loyalty_members.tier_id in place" (a data change without DDL).
- **Future work (Sec. 7, verbatim):** "... composing longer chains of business events, deeper multi-document rules, and point-in-time state changes".
- **Relevance:** The closest benchmark *generator* for ARGUS. Its calendar could be replayed to make an interleaved evaluation, but the paper does not do this.

#### C2. WarehouseReliabilityBench / QueryProof ("Business Truth, not SQL Accuracy")
- **Authors / venue:** Morris Lee. arXiv:2608.09254 (Aug 2026). **PARTIAL.**
- **Content:** 400 frozen tasks over two synthetic warehouses. The schema-drift stratum is defined as "A column the obvious query would use has been deprecated or renamed." On the 8 test schema-drift questions QueryProof scores 1.000 versus 0.000 for every baseline (Sec. 6). The static validator rejects "retired columns" using a semantic layer.
- **Relevance:** Drift is a static task category against a hand-maintained semantic layer that already knows the retired columns. There is no timeline and no detection.

#### C3. LiveSQLBench (BIRD team)
- **Venue:** GitHub/HF benchmark, no paper located; the repo's own citation is `@misc{livesqlbench2025}`. **README read.**
- **Content:** "continuously evolving" means new DBs and tasks are added in each release. LiveSQLBench-Large-v1 (2026-03-02) adds "**Business Rule Drift** (Live Context-Learning): Business rules embedded in external knowledge can change across releases, requiring models to adapt to updated context rather than relying on memorized patterns."
- **Relevance:** Drift here is *knowledge-base* drift *across releases*. It is neither schema drift nor a within-deployment timeline.

#### C4. DySQL-Bench ("Rethinking Text-to-SQL: Dynamic Multi-turn SQL Interaction for Real-world Database Exploration")
- **Authors / venue:** Linzhuang Sun et al. Findings of ACL 2026 (aclanthology 2026.findings-acl.1654). **PARTIAL.**
- **Content:** Multi-turn CRUD; the DB state changes via INSERT/UPDATE/DELETE within a task, and success is judged by state hashing. 1,072 tasks over 13 domains. GPT-4o reaches 58.34% overall and 23.81% Pass^5.
- **Relevance:** State changes are caused by the agent itself within a session. There is no external drift and no schema change.

#### C5. Temporal NL interfaces
- TDBench (arXiv:2508.02045), the temporal-NLIDB paper (EMNLP 2022 Industry), and TPC-BiH (time-travel queries, non-NL) were found by search only (**ABSTRACT/snippet**).
- None pairs NL questions with *schema versions*.

### D. DB-side drift and classic schema evolution (what classic DB work already does)

#### D1. Toward Drift-Aware Database Benchmarking (DriftBench) (seed)
- **Access:** FULL.
- **Taxonomy:**
  - Data drift: scaling cardinality, distribution shift, injecting outliers, plus a fourth operation (Sec. 2.1). Definition 1 is stated "over the same schema S", so schema change is excluded from the formal definition; the intro only notes that "even schema modifications" lack definitions.
  - Workload drift: predicate distributions, selectivity, structure, payload.
  - Temporal drift: trends and cycles.
- **Method:** DriftSpec (YAML) feeds DriftBench, which generates drifted data and workloads, including multi-table propagation through FKs.
- **Evaluation:** Case studies on cardinality estimators (MSCN, Naru, PostgreSQL). "Q-error increases ... as data evolves" because models rely on "stale statistics or models that are not updated in time". Learned indexes are covered in the artifacts.
- **Open challenges (Sec. 6, verbatim):** "Achieving automation demands monitoring- and history-driven models that infer drift types and trigger conditions from system logs or workload traces." Also: "Drift generation itself is not the goal. The real opportunity lies in using observed performance regressions ... to guide system repair and continuous improvement."
- **Forward citations** (Semantic Scholar, arXiv:2510.10858): Redbench (arXiv:2511.13059) and "DecayBench" (doi:10.3390/math14173045, not read). The PVLDB DOI had no citations indexed.
- **Relevance:** Gives ARGUS a formal vocabulary for *value-distribution drift without DDL*. It also shows the DB community frames drift as a benchmark input to internal components, not as an NL-interface knowledge problem.

#### D2. PRISM / PRISM++ (Curino, Moon, Zaniolo, Deutsch, et al.)
- **Access:** ABSTRACT / bibliographic.
- PRISM workbench: VLDB 2008. PRISM++ "Update Rewriting and Integrity Constraint Maintenance in a Schema Evolution Support System": PVLDB 4, doi:10.14778/1921071.1921078. Journal version: "Automating the database schema evolution process", VLDB J. 2013, doi:10.1007/s00778-012-0302-X.
- **Content:** Schema Modification Operators (SMOs) and ICMOs. Queries and updates are rewritten automatically from the old schema to the new. Evaluated on evolution histories, e.g. Ensembl (410+ schema versions in 9 years) and Wikipedia (240+ versions in 6 years) per search snippets.
- **Relevance:** The precedent for *rewriting* artifacts across a known evolution. It assumes the SMO sequence is *declared*; ARGUS must *observe* DDL and does not rewrite learned knowledge, only invalidates it. A future ARGUS could map DDL to SMOs to *repair* hypotheses (e.g. RENAME COLUMN) instead of discarding them.

#### D3. CoDEL / BiDEL / InVerDa (Herrmann, Voigt, Behrend, Lehner)
- **Access:** ABSTRACT.
- CoDEL appeared at ADBIS 2015 and is relationally complete, built on PRISM++ SMOs. BiDEL/InVerDa (arXiv:1608.05564) support bidirectional, co-existing schema versions.
- **Relevance:** Multi-schema-version access. Background for versioned DBs.

#### D4. Mapping adaptation under evolving schemas (ToMAS)
- **Access:** ABSTRACT.
- Velegrakis, Miller, Popa, VLDB 2003, pp. 584-595. "the tool detects mappings that are made inconsistent by a schema change and incrementally modifies the mappings in response."
- **Relevance:** The closest classic analogue to ARGUS. Derived artefacts (mappings) are checked for consistency after a schema change and incrementally adapted. That work targets declarative mappings; ARGUS targets LLM-derived hypotheses.

#### D5. EVE: view synchronization (Rundensteiner et al.)
- **Access:** ABSTRACT.
- "The EVE approach: view synchronization in dynamic distributed environments", IEEE TKDE 2002. View definitions are evolved when source schemas change, rather than disabled.

#### D6. PostgreSQL plan cache invalidation
- **Access:** source docs and mailing lists, snippet-level.
- The plan cache tracks exact dependencies on relations, user-defined functions, and domains. Invalidation is driven by relcache/syscache callbacks. Schemas, operators, and operator classes are invalidated coarsely. A recent pgsql-hackers thread reports a race in which a stale generic plan survives.
- **Relevance:** Establishes that *dependency-tracked invalidation on catalog change* is standard inside the DBMS. ARGUS's contribution is exporting this discipline to LLM-derived knowledge outside the DBMS. This is a claim of novelty in application, not in the technique.

#### D7. Agentic Cloud Data Engineering ("Governing Cloud Data Pipelines with Agentic AI")
- **Authors / venue:** Kirubakaran et al. arXiv:2512.23737 (Dec 2025). **PARTIAL.**
- **Content:** A "Schema Agent: Identifies schema drift and recommends reconciliation strategies". Drift is injected as column add/remove/type change on TPC-DS ingestion. The paper reports 45% lower MTTR.
- **Relevance:** Online schema-drift detection by an LLM agent, but for ETL pipelines, not NL querying or knowledge repair.

#### D8. LLM-Augmented Data Engineering Agents for Schema Evolution Handling in Streaming and Batch Pipelines
- Mesala & Meesala, 2026 IEEE 13th Int. Conf. on Intelligent Systems (IS), doi:10.1109/IS71416.2026.11727340.
- **UNVERIFIED content: metadata only (Crossref + Semantic Scholar); no abstract available.** It cites EvoSchema.

### E. Classic Text-to-SQL robustness benchmarks (background; static perturbations)

| Benchmark | Venue | Access | Change type | Headline |
|---|---|---|---|---|
| Spider-Syn (Gan et al.) | ACL 2021 (arXiv:2106.01065) | ABSTRACT+tables | NLQ synonyms for schema words | Accuracy "dramatically drops"; exact-match accuracy, RAT-SQL+BERT trained on Spider: 69.7% on Spider dev vs 48.2% on Spider-Syn dev (Table 1) |
| Spider-Realistic (Deng et al., STRUG) | NAACL 2021 (arXiv:2010.12773) | ABSTRACT | Explicit column mentions removed from NLQ | Evaluation set only |
| ADVETA (Pi et al.) | ACL 2022 (arXiv:2212.09994) | PARTIAL | Table-side: RPL (replace column names), ADD (add distractor columns) | Relative drop "as high as 53.1%" (RPL) and 25.6% average (ADD); with oracle linking, ETA RPL 27.6%->55.7% |
| Dr.Spider (Chang et al.) | ICLR 2023 (arXiv:2301.08881) | PARTIAL | 17 perturbations, 3 DB-side: schema-synonym, schema-abbreviation, DBcontent-equivalence | "the most robust model suffers from a 14.0% performance drop overall and a 50.7% performance drop on the most challenging perturbation" |

All of these are *static, single-shot* perturbations of Spider. None involves a sequence over time, detection, or memory.

---

## 3. Closest-to-ARGUS ranking (top 5)

1. **Invalidation Contracts (arXiv:2609.00243).**
   - Mechanism match: version-stamped cached LLM knowledge, a drift stream with scheduled events, eviction precision as a metric, and a measured result that table-level eviction is harmful while row-level eviction is precise.
   - Its future work proposes column-level dependency edges.
   - Mismatch: API agents rather than Text-to-SQL, server-signalled freshness, and row/rule drift rather than DDL.
2. **EvoSchema (PVLDB 18(10), 2025).**
   - Problem match: Text-to-SQL under schema evolution, with a 10-operation change taxonomy.
   - Mismatch: offline training robustness only; no detection or memory.
3. **Living Context Graphs (arXiv:2611.20976).**
   - System match: Text-to-SQL with persistent learned semantics (including inferred relationships) and node-level invalidation and revival.
   - Mismatch: invalidation is failure-gated, not change-detected, and the DBs are static.
4. **SQL Query Engine (arXiv:2604.16511).**
   - Explicitly names ARGUS's exact mechanism as missing: "An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension."
   - Its cache is coarse (a whole schema description per session).
5. **SynthCorp (arXiv:2611.14765).**
   - Benchmark match: a calendar of schema-drift events (column launch, rekeyed migration, versioned cutover) with provenance logs.
   - Mismatch: questions are posed only on the final snapshot.

Next closest: SDAM (schema-anchored memory, no invalidation), MEM-SQL (states schema drift and memory retirement as open), Continual-Learning/JPMC (states staleness as a limitation), ToMAS (classic analogue: detect inconsistent mappings after a schema change and adapt them incrementally).

---

## 4. Gap signals

### Q1. Does any work DETECT drift online and then repair LLM-derived knowledge (not just measure accuracy drops)?

**Not in Text-to-SQL, as far as this search found.** The closest items are partial:

- *Invalidation Contracts* detects and repairs LLM-cached knowledge, but in API agents, with the server pushing version stamps: "attaches version stamps and cacheability hints to every recovery suggestion so the client can evict stale entries without trial and error" (Abstract). It does not observe a DB catalog, and handles no DDL.
- *Living Context Graphs* repairs learned Text-to-SQL context, but the trigger is query failure, not detected change: "A failed execution marks every keyword and concept node that supplied the failing context sql_failed". B1 shows why failure-gating is insufficient: "A cached family that stops producing errors stops being observable" (Invalidation Contracts, Sec. 6.3).
- *Agentic Cloud Data Engineering* detects schema drift online ("Schema Agent: Identifies schema drift and recommends reconciliation strategies"), but in ETL pipelines, not NL interfaces or LLM knowledge.
- Explicit statements that this is missing in Text-to-SQL:
  - SQL Query Engine Sec. 8.6: "An automatic invalidation mechanism (e.g., listening to PostgreSQL DDL events) would be a useful extension". Future work: "integrating automatic schema change detection".
  - MEM-SQL Sec. 7: "how adding, updating and retiring memory affects performance in dynamic settings remains open".
  - Continual Learning (JPMC) Sec. 6: "memories based on outdated schema knowledge may become less reliable over time".
  - Agent-memory survey: "Version tracking and schema validation on stored tool-use records are essential but rarely implemented."
- Classic DB precedent exists for *derived artefacts* other than LLM knowledge: ToMAS (mappings), EVE (views), PRISM++ (queries and updates), and PostgreSQL's plan cache. ARGUS's novelty lies in applying catalog-driven, dependency-scoped invalidation to *LLM-inferred hypotheses* (including inferred FKs). Dependency-tracked invalidation itself is not new.

### Q2. Does any benchmark interleave questions with a timeline of schema changes?

**No Text-to-SQL benchmark found does this.**

- EvoSchema applies each perturbation independently ("NLQ stays fixed while the schema and gold SQL are modified"), with no ordering or sequence.
- SynthCorp has a calendar of schema-change events but generates tasks over the final materialised estate. Its future work lists "point-in-time state changes".
- WarehouseReliabilityBench has a static schema-drift stratum of 8 test questions.
- LiveSQLBench drifts business rules *across releases*.
- MEM-SQL: "HARE does not model schema drift".
- The only interleaved drift *stream* found is outside Text-to-SQL: Invalidation Contracts' 36-episode stream ("after episode 11 the code table rotates, which is breaking ... after episode 23 the token table takes a benign version bump"). That design (breaking event plus benign control event, scored by eviction precision) is a good template for an ARGUS benchmark.

### Q3. Does any work handle value-distribution drift with no DDL?

**In DB internals, yes; in Text-to-SQL, no.**

- DriftBench formalises data drift "over the same schema S" (cardinality and distributional drift, outliers). It evaluates only cardinality estimators and learned indexes and notes they "rely on stale statistics or models that are not updated in time".
- Invalidation Contracts handles row-level reference-data rotation with no DDL ("these codes rotate on a business schedule, which is the paper's breaking drift event"), but in API agents.
- In Text-to-SQL, the only acknowledgements found:
  - The LLM Text-to-SQL survey (Liu et al., arXiv:2408.05109) on value indexes: "building indexes is time-consuming, and frequent changes to database content require continuous updates, adding overhead".
  - MEM-SQL on concept-definition drift ("the month a fiscal year starts").
  - LiveSQLBench's business-rule drift.
  - SynthCorp's in-place UPDATE of tiers.
- Dr.Spider's DBcontent-equivalence is a static *representation* change that also replaces columns, so it is not no-DDL drift.
- **Gap:** no Text-to-SQL work detects value-distribution drift (new categorical values, shifted ranges, FK-inference evidence that no longer holds) and invalidates knowledge on that basis. ARGUS's SQLite metadata fingerprinting plus DDL triggers cover *schema* drift; value drift without DDL would need statistics fingerprints. That is a natural extension and an open gap.

### Other gap signals
- **Granularity:** No Text-to-SQL work evaluates *granularity* of invalidation (table vs column vs entry). Invalidation Contracts shows it matters a lot (precision 1.00 vs 0.25; first-try rate falls to 0% with table-level eviction).
- **Counter-argument to address:** "When Evidence Changes" finds re-reading cheaper than maintaining memory on short records. ARGUS should show its maintained knowledge (FK inference, profiling) is expensive enough to re-derive that targeted invalidation pays off. This needs a cost break-even analysis.
- **Repair, not just evict:** classic SMO-based rewriting (PRISM++) suggests repairing hypotheses on RENAME rather than discarding them. No LLM work found does this.

---

## 5. BibTeX (verified works only)

```bibtex
@article{zhang2025evoschema,
  title   = {EvoSchema: Towards Text-to-SQL Robustness Against Schema Evolution},
  author  = {Zhang, Tianshu and Qian, Kun and Sahai, Siddhartha and Tian, Yuan and Garg, Shaddy and Sun, Huan and Li, Yunyao},
  journal = {Proceedings of the VLDB Endowment},
  volume  = {18}, number = {10}, pages = {3655--3668}, year = {2025},
  doi     = {10.14778/3748191.3748222},
  note    = {arXiv:2603.10697}
}
@article{he2026evoagentsql,
  title   = {EvoAgent-SQL: An Evolutionary Multi-Agent Text2SQL Framework Integrating User Feedback and Reflective Adaptation},
  author  = {He, Bin and Du, Yanshu and Meng, Hao and Tang, Shengbing and Zhang, Ting and Song, Longfei},
  journal = {Symmetry}, volume = {18}, number = {5}, pages = {792}, year = {2026},
  doi     = {10.3390/sym18050792}
}
@article{liu2026driftaware,
  title   = {Toward Drift-Aware Database Benchmarking},
  author  = {Liu, Guanli and Borovica-Gajic, Renata},
  journal = {Proceedings of the VLDB Endowment},
  volume  = {19}, number = {8}, pages = {1818--1825}, year = {2026},
  doi     = {10.14778/3811243.3811254}
}
@misc{liu2025driftbench,
  title  = {DriftBench: Defining and Generating Data and Query Workload Drift for Benchmarking},
  author = {Liu, Guanli and Borovica-Gajic, Renata},
  year   = {2025}, eprint = {2510.10858}, archivePrefix = {arXiv}
}
@inproceedings{kanchinadam2026samedata,
  title     = {Same Data, Different Schemas: Robustness of LLM-based Text-to-SQL},
  author    = {Kanchinadam, Nitin and Menachery, Aditya and Deshpande, Amol},
  booktitle = {Proceedings of the Ninth International Workshop on Exploiting Artificial Intelligence Techniques for Data Management (aiDM '26)},
  year      = {2026}, doi = {10.1145/3814940.3815329},
  note      = {arXiv:2605.25838}
}
@misc{wu2026invalidation,
  title  = {Invalidation Contracts for Cross-Episode Agent Memory},
  author = {Wu, Michael and Canedo, Arquimedes},
  year   = {2026}, eprint = {2609.00243}, archivePrefix = {arXiv}
}
@misc{agrawal2026lcg,
  title  = {Living Context Graphs: Continual Semantic Learning for Enterprise Data Reasoning},
  author = {Agrawal, Varun and Srivastava, Ayush and Gujar, Eshan and others},
  year   = {2026}, eprint = {2611.20976}, archivePrefix = {arXiv}
}
@misc{ijaz2026sqlqueryengine,
  title  = {SQL Query Engine: A Self-Healing LLM Pipeline for Natural Language to PostgreSQL Translation},
  author = {Ijaz, Muhammad Adeel},
  year   = {2026}, eprint = {2604.16511}, archivePrefix = {arXiv}
}
@misc{xu2026sdam,
  title  = {SDAM: Structure-Difference-Aware Memory Evolution for Complex Text-to-SQL},
  author = {Xu, Keyan and Wang, Dingzirui and Zhang, Xuanliang and Zhu, Qingfu and Che, Wanxiang},
  year   = {2026}, eprint = {2608.12338}, archivePrefix = {arXiv}
}
@misc{wang2026memsql,
  title  = {MEM-SQL: Memory-Empowered Text-to-SQL},
  author = {Wang, Xiaoqi and Pei, Wenqi and Hou, Shizheng and Liu, Yilai and Chen, Han and Li, Boyan and Luo, Yuyu and Du, Hongyang},
  year   = {2026}, eprint = {2611.18338}, archivePrefix = {arXiv}
}
@misc{cook2025continual,
  title  = {Continual Learning of Domain Knowledge from Human Feedback in Text-to-SQL},
  author = {Cook, Thomas and Patel, Kelly and Vellaichamy, Sivapriya and Sehwag, Udari Madhushani and Rahimi, Saba and Zeng, Zhen and Ganesh, Sumitra},
  year   = {2025}, eprint = {2511.10674}, archivePrefix = {arXiv}
}
@misc{zhang2026synthcorp,
  title  = {SynthCorp: A Platform for Creating Benchmarks for Data Agents},
  author = {Zhang, Jiani and Garg, Manav and Lai, Eugenie and Zhen, Cheng and Sharma, Eva and Pan, Yang and Lin, Yaming and Halevy, Alon},
  year   = {2026}, eprint = {2611.14765}, archivePrefix = {arXiv}
}
@misc{lee2026businesstruth,
  title  = {Business Truth, not SQL Accuracy: A Rule-Gated 7B Analytics Agent Outperforms a Direct-Prompted 32B Baseline},
  author = {Lee, Morris},
  year   = {2026}, eprint = {2608.09254}, archivePrefix = {arXiv}
}
@inproceedings{sun2026dysql,
  title     = {Rethinking Text-to-SQL: Dynamic Multi-turn SQL Interaction for Real-world Database Exploration},
  author    = {Sun, Linzhuang and others},
  booktitle = {Findings of the Association for Computational Linguistics: ACL 2026},
  year      = {2026}, note = {aclanthology.org/2026.findings-acl.1654}
}
@misc{chu2026evidence,
  title  = {When Evidence Changes: Evaluating Memory Repair and Re-reading in Language-Model Agents},
  author = {Chu, Wenhui},
  year   = {2026}, eprint = {2610.03902}, archivePrefix = {arXiv}
}
@misc{chao2026stale,
  title  = {STALE: Can LLM Agents Know When Their Memories Are No Longer Valid?},
  author = {Chao, Hanxiang and Bai, Yihan and Sheng, Rui and Li, Tianle and Sun, Yushi},
  year   = {2026}, eprint = {2605.06527}, archivePrefix = {arXiv}
}
@misc{chen2026planfence,
  title  = {Fresh Memory, Stale Plans: Derivation Currency for Distributed LLM-Agent Memory},
  author = {Chen, Evan and Wang, Shiqiang and Brinton, Christopher G.},
  year   = {2026}, eprint = {2609.03340}, archivePrefix = {arXiv}
}
@misc{rao2026credit,
  title  = {Credit Without Context: Rethinking Execution Accuracy in Retrieval-Augmented Text-to-SQL},
  author = {Rao, Arjun and Gopinath, Nishant},
  year   = {2026}, eprint = {2612.11688}, archivePrefix = {arXiv}
}
@misc{zhang2026friendlydesign,
  title  = {The Case for Text-to-SQL Friendly Logical Database Design},
  author = {Zhang, Shi Heng and Miao, Zhengjie and Wang, Jiannan},
  year   = {2026}, eprint = {2606.03145}, archivePrefix = {arXiv}
}
@misc{tu2026nl2sqlrobust,
  title  = {LLM NL2SQL Robustness: Surface Noise vs. Linguistic Variation in Traditional and Agentic Settings},
  author = {Tu, Lifu and Wang, Rongguang and Sheng, Tao and Ravi, Sujjith and Roth, Dan},
  year   = {2026}, eprint = {2603.17017}, archivePrefix = {arXiv}
}
@article{daviran2026sqlexchange,
  title   = {SQL-Exchange: Transforming SQL Queries Across Domains},
  author  = {Daviran, Mohammadreza and Lin, Brian and Rafiei, Davood},
  journal = {Proceedings of the VLDB Endowment},
  volume  = {19}, number = {6}, pages = {1291--1304}, year = {2026},
  doi     = {10.14778/3797919.3797935}
}
@inproceedings{chang2023drspider,
  title     = {Dr.Spider: A Diagnostic Evaluation Benchmark towards Text-to-SQL Robustness},
  author    = {Chang, Shuaichen and Wang, Jun and Dong, Mingwen and Pan, Lin and Zhu, Henghui and Li, Alexander Hanbo and Lan, Wuwei and Zhang, Sheng and Jiang, Jiarong and Lilien, Joseph and Ash, Steve and Wang, William Yang and Wang, Zhiguo and Castelli, Vittorio and Xiang, Bing and Ng, Patrick},
  booktitle = {International Conference on Learning Representations (ICLR)}, year = {2023},
  note      = {arXiv:2301.08881}
}
@inproceedings{gan2021spidersyn,
  title     = {Towards Robustness of Text-to-SQL Models against Synonym Substitution},
  author    = {Gan, Yujian and Chen, Xinyun and Huang, Qiuping and Purver, Matthew and Woodward, John R. and Xie, Jinxia and Huang, Pengsheng},
  booktitle = {Proceedings of ACL 2021}, year = {2021}, note = {arXiv:2106.01065}
}
@inproceedings{deng2021strug,
  title     = {Structure-Grounded Pretraining for Text-to-SQL},
  author    = {Deng, Xiang and Awadallah, Ahmed Hassan and Meek, Christopher and Polozov, Oleksandr and Sun, Huan and Richardson, Matthew},
  booktitle = {Proceedings of NAACL 2021}, year = {2021}, note = {Introduces Spider-Realistic; arXiv:2010.12773}
}
@inproceedings{pi2022adveta,
  title     = {Towards Robustness of Text-to-SQL Models Against Natural and Realistic Adversarial Table Perturbation},
  author    = {Pi, Xinyu and Wang, Bing and Gao, Yan and Guo, Jiaqi and Li, Zhoujun and Lou, Jian-Guang},
  booktitle = {Proceedings of ACL 2022}, year = {2022}, note = {arXiv:2212.09994}
}
@misc{fuerst2024footballdb,
  title  = {Evaluating the Data Model Robustness of Text-to-SQL Systems Based on Real User Queries},
  author = {F{\"u}rst, Jonathan and Kosten, Catherine and Nooralahzadeh, Farhad and Zhang, Yi and Stockinger, Kurt},
  year   = {2024}, eprint = {2402.08349}, archivePrefix = {arXiv},
  note   = {Listed as EDBT 2025 in EvoSchema's references; venue not independently verified}
}
@inproceedings{velegrakis2003mapping,
  title     = {Mapping Adaptation under Evolving Schemas},
  author    = {Velegrakis, Yannis and Miller, Ren{\'e}e J. and Popa, Lucian},
  booktitle = {Proceedings of the 29th International Conference on Very Large Data Bases (VLDB)},
  pages     = {584--595}, year = {2003}
}
@misc{liu2024t2sqlsurvey,
  title  = {A Survey of Text-to-SQL in the Era of LLMs: Where are we, and where are we going?},
  author = {Liu, Xinyu and Shen, Shuyu and Li, Boyan and Ma, Peixian and Jiang, Runzhi and Zhang, Yuxin and Fan, Ju and Li, Guoliang and Tang, Nan and Luo, Yuyu},
  year   = {2024}, eprint = {2408.05109}, archivePrefix = {arXiv}
}
```

PRISM, PRISM++, CoDEL, and EVE are verified only to bibliographic level (DOIs listed in Sec. D). BibTeX is omitted for them until the PDFs are checked.

---

## 6. Search log

| # | Query | Where | What it turned up |
|---|---|---|---|
| 1 | EvoSchema text-to-SQL schema evolution benchmark arXiv | WebSearch | arXiv:2603.10697 and the PVLDB 18 page; confirmed both IDs |
| 2 | EvoAgent-SQL Symmetry MDPI 2026 schema | WebSearch | Not found by search; EvolSQL, EvoOntology (2609.15779) |
| 3 | DriftBench PVLDB text-to-SQL drift benchmark | WebSearch | PVLDB vol19 p1818 (Liu & Borovica-Gajic); arXiv:2510.10858 |
| 4 | https://arxiv.org/html/2603.10697 | WebFetch | EvoSchema full text |
| 5 | https://doi.org/10.3390/sym18050792 -> mdpi.com/2073-8994/18/5/792 (+ /htm) | WebFetch | EvoAgent-SQL verified; full HTML read |
| 6 | https://www.vldb.org/pvldb/vol19/p1818-liu.pdf | WebFetch + pdftotext | DriftBench PVLDB full text |
| 7 | text-to-SQL schema evolution LLM 2026 | WebSearch (extended) | Same Data Different Schemas (2605.25838), TRUST-SQL, EvoSQL, DexterSQL |
| 8 | "schema drift" text-to-SQL LLM agent memory invalidation | WebSearch | Invalidation Contracts (2609.00243), SDAM (2608.12338), memory survey (2603.07670), AgentSM |
| 9 | continual learning text-to-SQL database changes arXiv | WebSearch | JPMC continual learning (2511.10674), LECSP (2412.07246), "Learn from Yesterday" (2211.11226) |
| 10 | api.semanticscholar.org citations for arXiv:2603.10697 and DOI 10.14778/3748191.3748222 | WebFetch (blocked) then curl | arXiv ID returned 429; the DOI gave 13 citing papers (SynthCorp, Credit Without Context, TrustDABench, TRUST-SQL, IEEE IS 2026 schema-evolution agents, etc.) |
| 11 | arXiv PDFs batch (2605.25838, 2608.12338, 2609.00243, 2603.07670, 2511.10674, 2609.15779, 2608.24145, 2601.15709, 2603.16448) | curl + pdftotext | Full texts for reading and grepping |
| 12 | text-to-SQL benchmark evolving database schema changes over time timeline questions | WebSearch (extended) | DySQL-Bench, LiveSQLBench, SQL-Zero; no timeline benchmark |
| 13 | LLM database schema migration evolution query rewriting 2025 2026 arXiv | WebSearch | SQL-Exchange (PVLDB 19(6)), LITHE, GenRewrite, LLM-R2 |
| 14 | text-to-SQL data drift value distribution shift robustness database content changes | WebSearch | Oracle NL2SQL robustness (2603.17017), Dr.Spider, confidence under shift (2501.09527) |
| 15 | arXiv PDFs batch (2603.17017, 2606.03145, 2508.07087, 2301.08881, 2106.01065, 2010.12773, 2212.09994, 2402.08349, 2510.10858, DySQL ACL PDF) | curl + pdftotext | Texts for numbers and venues |
| 16 | LiveSQLBench BIRD live text-to-SQL benchmark versions schema evolution knowledge base | WebSearch, then raw GitHub README | "Business Rule Drift" in LiveSQLBench-Large-v1 |
| 17 | PRISM++ schema modification operators query rewriting Curino schema evolution | WebSearch | PRISM 2008, PRISM++ PVLDB 4, VLDB J 2013 |
| 18 | CoDEL schema evolution language Herrmann bidirectional database evolution | WebSearch | CoDEL (ADBIS 2015), BiDEL/InVerDa (1608.05564) |
| 19 | Semantic Scholar citations for arXiv:2510.10858, DOI 10.14778/3811243.3811254, 2605.25838, 2609.00243, 2511.10674, 2603.10697 | curl | New: When Evidence Changes (2610.03902), Living Context Graphs (2611.20976), MEM-SQL (2611.18338), Redbench, DecayBench; same EvoSchema list |
| 20 | arXiv PDFs (2610.03902, 2611.20976, 2611.18338, 2612.11688, 2611.14765) | curl + pdftotext | Full texts; SynthCorp schema-drift calendar |
| 21 | arXiv PDFs (2605.06527 STALE, 2609.03340 PlanFence) | curl + pdftotext | Adjacent memory-staleness work |
| 22 | "LLM-Augmented Data Engineering Agents for Schema Evolution Handling in Streaming and Batch Pipelines" | WebSearch + Crossref API | Metadata only (IEEE IS 2026); found 2512.23737 (Agentic Cloud Data Engineering) |
| 23 | temporal text-to-SQL benchmark versioned database natural language interface time-travel queries | WebSearch | TDBench (2508.02045), EMNLP'22 temporal NLIDB, TPC-BiH; nothing pairs NL with schema versions |
| 24 | Kohita "Exploring database normalization effects on SQL generation" CIKM 2025 | WebSearch | arXiv:2510.01989, CIKM 2025 |
| 25 | arXiv:2512.23737 PDF | curl + pdftotext | Schema Agent in ETL pipelines |
| 26 | PostgreSQL plan cache invalidation DDL relcache invalidation dependency tracking cached plans | WebSearch | plancache.c / inval.c; pgsql-hackers race reports |
| 27 | view maintenance under schema changes EVE evolvable view environment Rundensteiner view synchronization | WebSearch | EVE (TKDE 2002), SIGMOD'99 demo |
| 28 | schema mapping adaptation evolution Velegrakis Miller Popa "Mapping adaptation under evolving schemas" VLDB 2003 | WebSearch | ToMAS, VLDB 2003, pp. 584-595; VLDB J 2004 follow-up |
| 29 | arXiv API: all:schema AND all:evolution AND all:text-to-SQL | export.arxiv.org API | 8 hits: SDAM, Rose-SQL, EvoSchema, EvolSQL, RoboPhD... (no new schema-evolution Text-to-SQL) |
| 30 | arXiv API: abs:"schema drift" AND abs:SQL | export.arxiv.org API | 1 hit: post-graph-rag (2612.14093); "schema drift" there means KG ontology defects, not DB schema |
| 31 | arXiv API: abs:"schema change" AND abs:SQL AND abs:LLM | export.arxiv.org API | WarehouseReliabilityBench (2608.09254), Same Data, EvoSchema |
| 32 | arXiv API: abs:continual AND abs:"text-to-SQL" | export.arxiv.org API | 36 hits; relevant: LCG (2611.20976); others are not about change |
| 33 | arXiv API: abs:"database migration" AND abs:LLM | export.arxiv.org API | Oracle->PG migration, SQL2SQLBench, SQL Query Engine (2604.16511) |
| 34 | arXiv API: abs:"schema evolution" AND abs:"large language" | export.arxiv.org API | Coffer, AgentCAT, Compound Schema Registry (not relevant) |
| 35 | arXiv PDFs (2612.14093, 2608.09254, 2604.16511) | curl + pdftotext | **SQL Query Engine names DDL-event invalidation as future work**; WRB schema-drift stratum |
| 36 | text-to-SQL value retrieval index stale database content updates incremental refresh LSH CHESS new categorical values | WebSearch | CHESS, DeepEye-SQL, survey 2408.05109 (index-maintenance quote, then verified in its PDF) |
| 37 | "DecayBench" drift detection benchmark Mathematics MDPI 2026 | WebSearch | Not located by search (exists only as a Semantic Scholar record, doi:10.3390/math14173045); not read |
| 38 | arXiv API id_list for venue comments (2106.01065, 2010.12773, 2212.09994, 2402.08349, 2510.10858) | export.arxiv.org API | ACL 2021, NAACL 2021, ACL 2022 confirmed |

**Not done or limits:**
- Semantic Scholar rate-limited the arXiv-ID lookup for EvoSchema (the DOI lookup succeeded).
- Google Scholar was not queried.
- PRISM, PRISM++, CoDEL, EVE, and ToMAS PDFs were not read (abstract level only).
- CHESS was not checked for how it updates its LSH value index.
