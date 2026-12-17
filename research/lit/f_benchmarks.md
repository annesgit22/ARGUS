# (f) Text-to-SQL benchmarks and what each one assumes

Compiled 2026-12-10 for ARGUS (Text-to-SQL over undocumented, evolving relational DBs with persistent memory).
Method: I read the primary sources (arXiv PDFs pulled with `pdftotext`, official sites and GitHub READMEs, and arXiv API metadata for venues). "not stated" means I read the source and it doesn't give the number. "not checked" means I ran out of time before verifying. Rows marked **[computed]** are numbers I measured myself from the official released files (method in §4). They're reproducible, but they aren't taken from any paper.

Status: wrap-up version, written early at the coordinator's request. The items still marked "not checked" are listed at the end of §2.

---

## 1. Assumptions table

Column legend: **FK** = are foreign keys declared? **Names** = are column/table names clean or abbreviated? **Docs** = is documentation or "evidence" provided? **Evol** = does the schema or data change over time inside the benchmark? **Interleave** = are questions interleaved with those changes? **Mem** = is there a multi-session or persistent-memory setting? **Unans** = are unanswerable questions included?

| Benchmark | Year / venue | #DBs | #Questions | Avg tables / cols per DB | FK declared? | Names | Docs / evidence | Evol | Interleave | Mem | Unans | License | Metric |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Spider | 2018, EMNLP | 200 (paper); split 146/20/40 + 6 reused | 10,181 Q / 5,693 SQL | 5.1 tables (BIRD T1); 27.6 cols, 8.8 FKs (Spider §3); dev **[computed]** 4.05 tables / 22.05 cols | Yes, "created a relational database schema with foreign keys". **[computed]** dev: 20/20 DBs have ≥1 FK, mean 3.20 FKs/DB; 93.8% of gold JOIN-ON equalities match a declared FK. Test: 40/40 DBs, 89.1% | **Cleaned on purpose**: "we manually changed each column name back to regular words" | No | No | No | No | No (ambiguous Qs avoided by design) | CC BY-SA 4.0 (site) | Exact set match, execution; test-suite accuracy official since 2020-11-15 |
| Spider-Realistic | 2021, NAACL | Spider dev subset (not stated) | 508 | as Spider dev | as Spider | as Spider | No | No | No | No | No | not checked (Zenodo 10.5281/zenodo.5205322) | EX, EM |
| Spider-Syn | 2021, ACL | Spider DBs | 7,000 train + 1,034 dev | as Spider | as Spider | Only the NL side changes (synonyms); schema clean | No | No | No | No | No | not checked | EM |
| Spider-DK | 2021, EMNLP | Spider dev DBs | 535 (270 same, 265 modified) | as Spider | as Spider | clean | No (needs implicit domain knowledge) | No | No | No | No | not checked | EM |
| Dr.Spider | 2023, ICLR | Spider dev DBs | "15K pairs" of pre/post-perturbation examples; 17 test sets (3 DB, 9 NLQ, 5 SQL) | as Spider | as Spider | **Schema-synonym (2,619) and schema-abbreviation (2,853) perturbation sets**, column-equivalence 382 (sizes from Table 2; the PDF layout is garbled, so double-check) | No | Static perturbations, no timeline | No | No | No | not checked | EX/EM pre vs post (robustness drop) |
| BIRD | 2023, NeurIPS | 95 (69/11/15) | 12,751 (9,428/1,534/1,789) | 7.3 tables (paper T1); 54.2 cols (Spider2 T2, test); dev **[computed]** 6.82 tables / 72.55 cols (BEAVER also cites 6.8/72.5) | Yes. **[computed]** dev: 11/11 DBs have FKs, mean 9.27 FKs/DB (min 1, max 29); 91.3% of gold JOIN-ON equalities match a declared FK. Paper: 20% of DBs had "database constraints" generated | **Abbreviated**: "table and column names are frequently abbreviated", handled by description files with full names | **Yes**: per-DB description CSVs plus a per-question "external knowledge evidence" sentence | No | No | No | No | Paper datasheet: CC BY-NC 4.0; site (2024-04-27): CC BY-SA 4.0 | EX, VES → R-VES, Soft-F1 |
| BIRD-Critic (SWE-SQL) | 2025, NeurIPS | not stated (PG tasks run on BIRD DBs migrated to PostgreSQL) | 530 PG + 570 multi-dialect tasks; SQLite set of 500 (site, 2026-03-23) | not stated | not stated | as BIRD | issue descriptions | No | No | No | No | not checked | Success rate (test cases) |
| BIRD-Interact | 2026, ICLR (oral) | not stated in text I read | 600 (Full) + 300 (Lite) tasks, 2 sub-tasks each | not stated | not stated | LiveSQLBench DBs, "natural noise" | **Hierarchical knowledge base + metadata**; user simulator | DB state changes *within* a task: "state dependency… modified database states or the newly created objects" | Follow-up sub-task after DML/DDL (within one task) | **No cross-task memory**; "memory grafting" is an ablation that feeds GPT-5 other models' interaction histories | UNA() action for the simulator (rejecting unanswerable *user requests*) | not checked (arXiv CC BY-SA 4.0 is the paper license) | Success Rate, normalized reward |
| LiveSQLBench | 2025– (BIRD team; site, no paper found) | Base-Lite 18; Base-Full v1 22; Large-v1 18 | 270 / 600 / 480 | Large-v1 "~1K columns each, ~54 tables each" | not stated | "richer, noisier DB schemas/values" | Hierarchical KB (HKB-JSON) + column-meaning files | **Across releases**: "Business rules embedded in external knowledge can change across releases" (Business Rule Drift); DBs "regularly updated" | No (each release is evaluated on its own) | No | not stated | HF card: metadata cc-by-4.0 vs README cc-by-sa-4.0 (inconsistent) | Success rate (test cases) |
| Spider 2.0 (-Lite / -Snow / -DBT) | 2025, ICLR (oral) | Lite: 158 test DBs; Snow: 152 (paper T2) | Lite 547, Snow 547, DBT 68 (GitHub; original 632-task setting removed 2025-05-22) | Lite 803.6 cols/DB; Snow 812.1 | not stated | real enterprise names; nested/partitioned schemas | **Yes**: SQL-dialect docs and external knowledge files; 78 tasks have project-level docs | "dynamic tables that are updated daily" (BigQuery); gold answers updated via a data update log | No | No | No | MIT (repo) | Execution-result match on essential columns |
| BEAVER (v3, 2026-05) | arXiv 2409.02038 (PVLDB template; volume not final) | 3 warehouses: DW (Oracle, 97 tables / 1,530 cols), NW (5 MySQL DBs, 366 / 2,708), SP (2 MySQL DBs, 349 / 2,717) | 9,128 | 101.5 tables / 869.4 cols avg | **Largely no**: "no foreign key constraints are defined" in its Fig. 1 example; join relationships "frequently implicit". A third-party paper says BEAVER declares 127 FK relationships in total (arXiv 2610.33946) | **Cryptic/abbreviated** ("opaque or abbreviated naming conventions") | Limited; subtask annotations as oracle hints | Paper says enterprise schemas are "continuously evolving", but the benchmark is a static snapshot | No | No | No | Paper: CC BY-NC-ND 4.0 (VLDB text); data: not checked | EX + 5 subtask metrics (retrieval, join keys, column mapping, …) |
| EvoSchema | 2025, PVLDB 18(10) | built on BIRD (count not stated) | Eval 1,534 per perturbation type (e.g., Original 1,534; Merge Tables 1,139) | 7.3 tables/DB (its Table 1) | FKs are *maintained* under perturbation (renamed or removed consistently) | Rename perturbations | as BIRD | **10 perturbation types** (add/remove/rename/split/merge × column/table), but each is applied **independently**, with no ordered timeline | No; the NLQ is kept fixed per perturbation | No | Out-of-scope cases ("Remove Col in SQL", "Remove Tables"), with no gold SQL | CC BY-NC-ND 4.0 (PVLDB); arXiv shows CC BY 4.0 | Table Match F1, Column Match F1, EX |
| DriftBench (PVLDB 19(8)) | 2026, PVLDB 19(8):1818–1825 | n/a | n/a, **not a text-to-SQL benchmark** | n/a | n/a | n/a | n/a | Data + workload + temporal drift, defined "over the same schema S" | SQL workload replay only | No | n/a | CC BY-NC-ND 4.0 | DB-component metrics (card. estimation, indexing) |
| KaggleDBQA | 2021, ACL-IJCNLP | 8 | 272 | 2.25 tables (paper T1); 23.4 cols (Spider2 T2) | not stated | **Abbreviated/obscure**, e.g. "t_fed_rev", "c14, c25" | **Yes**: column/table descriptions from the original Kaggle documentation | No | No | No | 1/3 of collected Qs were "unexpressible in SQL" and **excluded** | not checked (DBs selected for "republishing-permissive license") | EM / EX; few-shot in-domain setting |
| SEDE | 2021, NLP4Prog workshop | 1 (Stack Exchange) | 12,023 (1,714 human-verified val+test) | 29 tables, 211 columns | not stated | real production names | titles/descriptions of queries | No (snapshot) | No | No | Under-specified utterances are present; no abstention label | not checked | PCM-F1 (partial component match) |
| AmbiQT | 2023, EMNLP | Spider dev DBs (modified) | "over 3000" | as Spider | as Spider | Synonym columns/tables added with ChatGPT | No | No | No | No | No; ambiguous Qs with 2 gold SQLs | not checked | Top-k coverage of both interpretations |
| AMBROSIA | 2024, NeurIPS D&B | 846 multi-table DBs, 16 domains | 4,242 SQL in total (question count not stated in text I read) | not stated | not stated | generated DBs | No | No | No | No | Ambiguous (scope/attachment/vague) | not checked | Recall over interpretations |
| TrustSQL | arXiv 2024 ("under review" on v6) | ATIS, Advising, EHRSQL + Spider (DB count not stated) | 2,555 / 2,769 / 7,473 / 8,561 per source | as sources | as sources | as sources | No | No | No | No | **Yes**: test sets 50/50 feasible/infeasible (5 infeasible types) | CC-BY-4.0 (datasheet) | Penalty-based reliability score |
| ScienceBenchmark | 2024, PVLDB 17 | 3 (CORDIS, SDSS, OncoMX) | 100 train + 100 test manual per DB, plus synthetic | CORDIS 19 tables / 82 cols; SDSS subset 6 tables / 61 cols; OncoMX 25 tables / 106 cols | not stated | **SDSS abbreviated** ("ra = right ascension"); NL labels added | NL labels for abbreviated columns | No | No | No | No | not checked | EX |
| FIBEN | 2020, PVLDB 13(11):2747–2759 | 1 | 300 | 152 tables | Repo reportedly shipped DDL "including FK-PK constraints" (search snippet only; **the repo now returns 404**) | not stated | Ontology provided | No | No | No | No | not checked | Accuracy |
| Archer | 2024, EACL | 20 (from Spider) | 1,042 EN + 1,042 ZH / 521 SQL | 7.55 tables / 45.25 cols | as Spider | clean | No (needs reasoning knowledge) | No | No | No | No | not checked | VA, EX |
| SParC | 2019, ACL | 200 (Spider) | 4,298 sequences, 12k+ Qs | as Spider | as Spider | clean | No | No | Context within a sequence | **Within-sequence context only** | No | not checked (CC BY-SA 4.0 per Yale site; not checked) | Question match, interaction match |
| CoSQL | 2019, EMNLP | 200 (Spider), 138 domains | 3k dialogues, 30k+ turns, 10k+ SQL | as Spider | as Spider | clean | No | No | No | Within-dialogue only | **Yes**: system must flag "unanswerable" and clarify ambiguity | not checked | QM, IM, plus response gen./DA |
| TACO | 2026, PVLDB 19(6):1386–1399 | open-domain data lake (count not checked) | 1,500 real + 13,000 synthetic | not checked | Figure 1 contrasts "well-defined schema" vs "Implicit foreign keys" | not checked | No | No | No | No | Ambiguous questions; cross-DB | CC BY-NC-ND 4.0 (paper) | not checked |
| Falcon | arXiv 2510.24762 (2025) | 28 | 600 (Chinese) | "hundreds of tables" (abstract) | Errors attributed to "implicit foreign-key relations" | Abbreviations, ambiguous column names | not checked | No | No | No | not checked | not checked | Execution comparator |
| TIDE-Bench | 2026, EMNLP main | BIRD DBs | 1,542 samples from 514 BIRD anchor SQLs | as BIRD | as BIRD | as BIRD | as BIRD | No (user-*intent* drift, not schema drift) | Multi-turn | Within-conversation | not checked | not checked | Chain identification, drift recognition-resolution |
| CORGI ("Agent Bain vs Agent McKinsey") | arXiv 2510.07309 (under review) | synthetic business DBs | not checked | not checked | not checked | not checked | not checked | No | No | No | No | not checked | LLM-judged open-ended responses |
| RBAC text-to-SQL | arXiv 2607.22115 (2026) | augments existing benchmarks | n/a | n/a | as source | as source | role/policy definitions | No | No | No | Must reject queries that violate access policy | not checked | utility + compliance |
| "Same Data, Different Schemas" | 2026, aiDM workshop | 2 domains, schemas generated from one E/R model | not checked | n/a | varies by "shredding" choice | clean | E/R spec optional | Equivalent schema variants, **no timeline** | No | No | No | not checked | Consistency heatmaps |
| Undocumented mobile DB forensics | arXiv 2608.21470 (2026) | 2 SQLite DBs (Android SMS, Snapchat) | not checked | not checked | **Undocumented**, no declared keys ("irregular schemas, ephemeral identifiers, polymorphic relationships") | irregular | **None** | No | No | No | No | not checked | Structural correctness of joins vs execution success |
| SNAILS | 2025, SIGMOD (PACMMOD 3(1) Art. 77) | real-world schemas (count not checked) | not checked | not checked | not checked | **Naturalness varied: regular/low/least** | No | No | No | No | No | not checked | Schema-linking accuracy |

---

## 2. Per-benchmark notes and stated limitations

**Spider (Yu et al., EMNLP 2018).** Spider deliberately removes the messiness ARGUS targets. Quote: "For table and column names, it is common to use abbreviations in databases… we manually changed each column name back to regular words so that the system only handled semantic parsing issues." The authors also built "a relational database schema with foreign keys" and manually fixed schemas that "missed some foreign keys". Ambiguous questions were excluded, and the paper says "future work needs to address this issue by having multi-turn interactions". The site stopped accepting Spider 1.0 submissions as of 2024-02-05. Our check confirms that every dev and test DB declares FKs and that around 90% of gold join conditions follow a declared FK. So Spider is an ideal base for a "strip the FKs" perturbation, because the declared FKs give ground truth for join discovery.

**Spider-Realistic / Syn / DK.** These change only the NL side, and the schema stays clean. Spider-Realistic (NAACL 2021) has 508 examples that remove explicit column-name mentions. Spider-Syn (ACL 2021) has 7,000 train and 1,034 dev examples with synonym substitution "to simulate the scenario where users… may not have the knowledge of table schemas". Spider-DK (EMNLP 2021) has 535 pairs, 265 of them modified to need domain knowledge.

**Dr.Spider (ICLR 2023).** This is the closest existing "messy schema" variant of Spider. Its DB perturbations are schema-synonym, **schema-abbreviation** (column names replaced using "an abbreviation dictionary from a public abbreviation website", sampled five times) and DBcontent-equivalence. The authors call DBcontent-equivalence the hardest perturbation. Dr.Spider does **not** remove FKs, and the perturbations are static one-shot copies.

**BIRD (Li et al., NeurIPS 2023).** Of the 95 DBs, 32% come from Kaggle, 48% from the CTU Prague relational repository and 20% were synthesized "with… generating database constraints". Names are abbreviated, but each DB has a description file giving the "full schema names" and value descriptions, plus per-question evidence. So BIRD has messy names that are fully documented. It doesn't model undocumented DBs. The license is inconsistent: the paper's datasheet says CC BY-NC 4.0, and the site says it moved to CC BY-SA 4.0 in April 2024. The dev set has been cleaned more than once: 2023-09-25, and "bird-sql-dev-1106" released 2025-11-13. The current `dev.zip` contains `dev_20240627`. Known caveat: about 425 train gold SQLs fail to execute (LearNAT, arXiv 2504.02327, via search snippet; not independently verified).

**BIRD-Critic / SWE-SQL (NeurIPS 2025).** SQL *debugging* of user issues, with 530 PostgreSQL tasks and 570 multi-dialect tasks. It isn't really text-to-SQL, and it has no evolution or memory.

**BIRD-Interact (ICLR 2026).** The nearest thing to "state". The authors claim "A key contribution… is the introduction of state dependency between" sub-tasks, so follow-ups must reason over modified DB states or newly created tables. But there are only 2 sub-tasks per task, the state is reset between tasks, and nothing persists across sessions. The benchmark includes "Environmental ambiguities" (e.g., NULL in critical fields). Its "memory grafting" is an analysis that grafts other models' clarification histories into GPT-5. It is not a benchmark setting.

**LiveSQLBench (BIRD team, 2025–).** It is "contamination-free" through rolling releases, and the hidden test of one release becomes the next release's dev set. **Business Rule Drift**: "Business rules embedded in external knowledge can change across releases… requiring models to adapt to updated context rather than relying on memorized patterns." This is drift in *documentation/knowledge* across releases. It isn't schema drift within one agent's lifetime, and nothing is interleaved. The site and HF cards don't mention FKs. Ground truth is gated by email.

**Spider 2.0 (ICLR 2025).** Enterprise scale (around 800 columns per DB) with dialect docs. The paper notes "dynamic tables that are updated daily", but evaluation is a single snapshot, and the gold answers are maintained through a data update log (GitHub 2025-01-10). It is MIT-licensed. Snowflake access was disrupted on 2026-08-12 (GitHub news).

**BEAVER (v3, May 2026).** The strongest match to "undeclared keys and cryptic names". "Private enterprise data warehouses… schemas are often large, heterogeneous, and continuously evolving, containing hundreds or thousands of tables with cryptic column names and limited documentation. Join relationships are frequently implicit rather than explicitly declared." Join-key detection is an annotated subtask. **But** BEAVER is a static snapshot, with no timeline, no interleaving and no memory. Data is anonymized at the instance level. Its numbers changed across arXiv versions, and this file uses v3.

**EvoSchema (PVLDB 18(10), 2025).** The only text-to-SQL benchmark built around schema *evolution*. Its limitations: perturbations are independent (one change per instance, not a sequence), FKs are kept consistent rather than dropped, the NLQ stays fixed, and there's no agent state. The authors report "around 30% low-quality data" in LLM-generated split/merge tables, which needed human checking.

**DriftBench (PVLDB 19(8), 2026).** Not text-to-SQL. "Let D1 and D2 denote two versions of a dataset over the same schema S", so schema changes are explicitly out of scope for its data drift definition. It is useful only as a *specification* model (DriftSpec YAML) for scripting data drift in an ARGUS timeline.

**KaggleDBQA (ACL 2021).** Real Kaggle DBs with "abbreviated and obscure" names and documentation. It proposes few-shot in-domain evaluation, which is the closest classic idea to "learning a DB over time", though only as static few-shot examples.

**SEDE (2021).** A single real DB (29 tables, 211 cols) with naturally occurring, under-specified questions. It uses PCM-F1 because exact match is too strict.

**AmbiQT / AMBROSIA / TrustSQL / CoSQL.** These cover ambiguity and abstention. Only TrustSQL (50% infeasible in test) and CoSQL (unanswerable dialogue acts) evaluate abstention directly. BIRD-Interact's UNA() handles unanswerable requests through the simulator.

**ScienceBenchmark / FIBEN / Archer.** Domain-complex DBs. SDSS is a genuinely abbreviated scientific schema. FIBEN has 152 tables but only 300 questions, and its repo seems gone.

**SParC / CoSQL / TIDE-Bench.** Multi-turn, but context is limited to one interaction. TIDE-Bench's "intent drift" is drift in what the *user* wants, not in the DB.

**2025–2026 adjacent work.** TACO (open-domain data lake, implicit FKs), Falcon (Chinese enterprise, implicit FKs), forensic undocumented-DB inference (2 SQLite DBs, no docs, no keys), RBAC benchmark, Same-Data-Different-Schemas, SNAILS (identifier naturalness). Memory *methods* for text-to-SQL exist but are evaluated on static benchmarks: MERIT (arXiv 2606.00547, EMNLP 2026) on BIRD-Interact/Spider2-Snow; MEM-SQL (arXiv 2611.18338); AgentSM (arXiv 2601.15709, not checked). The schema-free/query-log paper (arXiv 2610.33946) adapts BEAVER and confirms the "no documentation" framing.

**Not checked (time):** licenses for Spider-Realistic/Syn/DK, Dr.Spider, AmbiQT, AMBROSIA, Archer, KaggleDBQA, SEDE and BIRD-Interact data; AMBROSIA question count; TACO and CORGI sizes; SNAILS stats; MultiSpider, EHRSQL, ADVETA, Spider-CG and other perturbation sets not reviewed.

---

## 3. "Missing benchmark" analysis

**Question:** does ANY existing benchmark combine (i) undocumented or undeclared keys, (ii) a timeline of schema/data evolution, and (iii) questions interleaved along that timeline with persistent agent state?

**Answer: No, not among the benchmarks I verified.** Each criterion is covered somewhere, but never together:

| Benchmark | (i) undeclared keys / undocumented | (ii) evolution timeline | (iii) interleaved Qs + persistent state |
|---|---|---|---|
| BEAVER | **Yes**: "no foreign key constraints are defined"; "Join relationships are frequently implicit" | No (static snapshot, even though it calls real schemas "continuously evolving") | No |
| Forensic undocumented-DB (2608.21470) | **Yes**: "undocumented mobile application databases" | No | No |
| EvoSchema | No (FKs maintained; BIRD documentation retained) | **Partial**: 10 change types, but each applied independently, with no ordered sequence | No ("NLQ is kept fixed") |
| LiveSQLBench | No (HKB and column-meaning docs provided) | **Partial**: "Business rules… can change across releases"; DBs "regularly updated" | No (each release is evaluated independently) |
| Spider 2.0 | No (docs provided) | Data only: "dynamic tables that are updated daily", handled by updating gold answers | No |
| BIRD-Interact | No (KB + metadata provided) | Within-task only: "state dependency… modified database states" | **Partial**: 2 sub-tasks per task, no cross-task persistence |
| DriftBench | n/a | Data/workload drift "over the same schema S" | No NL questions |
| SParC / CoSQL / TIDE-Bench | No | No | Within-dialogue context only |
| Dr.Spider | Abbreviated names, but FKs kept | No | No |

**The gap ARGUS can fill:** a benchmark where (a) FKs are stripped and names abbreviated, with the original FKs kept as hidden ground truth for join discovery; (b) a scripted sequence of schema operations (rename/split/merge/add/drop, using EvoSchema's taxonomy) and data drift (DriftSpec-style) is applied in order, step by step; (c) questions are posed between versions, the agent's memory carries across all of them, and it is scored on staleness detection, re-learning cost and accuracy over time. Spider and BIRD dev are good seeds: our measurement shows about 90% of their gold join conditions follow declared FKs, so the stripped FKs serve as a clean oracle.

**Existing "messy" variants to reuse:** Dr.Spider schema-abbreviation/synonym sets (Spider dev); EvoSchema perturbed BIRD (github.com/zhangtianshu/EvoSchema); SNAILS low/least-natural identifier versions (github.com/kyleluoma/SNAILS). **I found no published Spider/BIRD variant with FKs stripped.** A search turned up none, and EvoSchema keeps FKs consistent.

---

## 4. Download info (checked 2026-12-10 with HTTP HEAD / partial reads)

| Item | URL | Size | Notes |
|---|---|---|---|
| Spider (full, incl. dev and now test) | https://drive.google.com/file/d/1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J (direct: `https://drive.usercontent.google.com/download?id=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J&export=download&confirm=t`) | **205,800,266 bytes (196 MB) zipped; 1,834,243,872 bytes uncompressed** (2,625 entries) | `spider_data.zip` contains dev.json (1,034 Q), tables.json, database/, test.json, test_tables.json, test_database/. There's no separate dev-only download. Linked from yale-lily.github.io/spider |
| BIRD dev | https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip | **346,207,293 bytes (~330 MB)**, Last-Modified 2024-06-29 | Contains `dev_20240627/` with dev.json, dev_tables.json, dev.sql, dev_tied_append.json, dev_databases.zip (345,997,266 bytes). The newer cleaned "bird-sql-dev-1106" is announced on the site (2025-11-13), but I didn't find its URL (not checked) |
| BIRD train | https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip | 8,919,543,554 bytes (~8.3 GB) | |
| LiveSQLBench | huggingface.co/datasets/birdsql/livesqlbench-base-lite (and -base-full-v1, -large-v1) | not checked | GT gated by email |
| Spider 2.0 | github.com/xlang-ai/Spider2 | not checked | Snow requires a Snowflake access form; Lite needs BigQuery credentials |
| Test-suite eval | github.com/taoyds/test-suite-sql-eval | n/a | |

**[computed] FK/size stats:** from the released files above, using `fkstats.py` in the session scratchpad. It counts tables, columns and FKs from `*tables.json` for the DBs referenced by each question file, and checks with a regex parse of `ON a.x = b.y` in the gold SQL whether each join equality matches a declared FK. The regex parse is approximate (it skips joins in WHERE clauses and unresolved aliases).
- Spider dev: 1,034 Q / 20 DBs; 4.05 tables (max 11), 22.05 cols (max 56); 3.20 FKs/DB (min 1, max 11); 0/20 DBs without FKs; 484/516 = 93.8% of join equalities match a declared FK.
- Spider test: 2,147 Q / 40 DBs; 4.50 tables, 19.62 cols; 3.62 FKs/DB; 0/40 without FKs; 1,098/1,232 = 89.1%.
- BIRD dev (20240627): 1,534 Q / 11 DBs; 6.82 tables (max 13), 72.55 cols (max 199); 9.27 FKs/DB (min 1, max 29); 0/11 without FKs; 1,294/1,418 = 91.3%.

---

## 5. BibTeX (verified via arXiv API metadata or the paper's own reference block)

```bibtex
@inproceedings{yu2018spider, title={Spider: A Large-Scale Human-Labeled Dataset for Complex and Cross-Domain Semantic Parsing and Text-to-SQL Task}, author={Yu, Tao and Zhang, Rui and Yang, Kai and Yasunaga, Michihiro and Wang, Dongxu and Li, Zifan and Ma, James and Li, Irene and Yao, Qingning and Roman, Shanelle and Zhang, Zilin and Radev, Dragomir}, booktitle={EMNLP}, year={2018}, note={arXiv:1809.08887}}
@inproceedings{li2023bird, title={Can LLM Already Serve as A Database Interface? A BIg Bench for Large-Scale Database Grounded Text-to-SQLs}, author={Li, Jinyang and others}, booktitle={NeurIPS}, year={2023}, note={arXiv:2305.03111}}
@inproceedings{deng2021structure, title={Structure-Grounded Pretraining for Text-to-SQL}, author={Deng, Xiang and Awadallah, Ahmed Hassan and Meek, Christopher and Polozov, Oleksandr and Sun, Huan and Richardson, Matthew}, booktitle={NAACL}, year={2021}, note={arXiv:2010.12773; Spider-Realistic}}
@inproceedings{gan2021syn, title={Towards Robustness of Text-to-SQL Models against Synonym Substitution}, author={Gan, Yujian and Chen, Xinyun and Huang, Qiuping and Purver, Matthew and others}, booktitle={ACL}, year={2021}, note={arXiv:2106.01065}}
@inproceedings{gan2021dk, title={Exploring Underexplored Limitations of Cross-Domain Text-to-SQL Generalization}, author={Gan, Yujian and Chen, Xinyun and Purver, Matthew}, booktitle={EMNLP}, year={2021}, note={arXiv:2109.05157}}
@inproceedings{chang2023drspider, title={Dr.Spider: A Diagnostic Evaluation Benchmark towards Text-to-SQL Robustness}, author={Chang, Shuaichen and others}, booktitle={ICLR}, year={2023}, note={arXiv:2301.08881}}
@inproceedings{lei2025spider2, title={Spider 2.0: Evaluating Language Models on Real-World Enterprise Text-to-SQL Workflows}, author={Lei, Fangyu and others}, booktitle={ICLR}, year={2025}, note={arXiv:2411.07763}}
@inproceedings{birdinteract2026, title={BIRD-INTERACT: Re-imagining Text-to-SQL Evaluation via Lens of Dynamic Interactions}, author={{BIRD Team} and others}, booktitle={ICLR}, year={2026}, note={arXiv:2510.05318}}
@inproceedings{li2025swesql, title={SWE-SQL: Illuminating LLM Pathways to Solve User SQL Issues in Real-World Applications}, author={Li, Jinyang and Li, Xiaolong and Qu, Ge and others}, booktitle={NeurIPS}, year={2025}, note={arXiv:2506.18951; BIRD-CRITIC}}
@article{chen2024beaver, title={BEAVER: An Enterprise Benchmark for Text-to-SQL}, author={Chen, Peter Baile and Yang, Devin and Li, Weiyue and Wenz, Fabian and Zhang, Yi and Tatbul, Nesime and Cafarella, Michael and Demiralp, {\c{C}}a{\u{g}}atay and Stonebraker, Michael}, journal={arXiv preprint arXiv:2409.02038}, year={2024}, note={v3, May 2026}}
@article{zhang2025evoschema, title={EvoSchema: Towards Text-to-SQL Robustness Against Schema Evolution}, author={Zhang, Tianshu and Qian, Kun and Sahai, Siddhartha and Tian, Yuan and Garg, Shaddy and Sun, Huan and Li, Yunyao}, journal={PVLDB}, volume={18}, number={10}, pages={3655--3668}, year={2025}, note={arXiv:2603.10697}}
@article{liu2026drift, title={Toward Drift-Aware Database Benchmarking}, author={Liu, Guanli and Borovica-Gajic, Renata}, journal={PVLDB}, volume={19}, number={8}, pages={1818--1825}, year={2026}, doi={10.14778/3811243.3811254}}
@inproceedings{lee2021kaggledbqa, title={KaggleDBQA: Realistic Evaluation of Text-to-SQL Parsers}, author={Lee, Chia-Hsuan and Polozov, Oleksandr and Richardson, Matthew}, booktitle={ACL-IJCNLP}, year={2021}, note={arXiv:2106.11455}}
@inproceedings{hazoom2021sede, title={Text-to-SQL in the Wild: A Naturally-Occurring Dataset Based on Stack Exchange Data}, author={Hazoom, Moshe and Malik, Vibhor and Bogin, Ben}, booktitle={NLP4Prog Workshop}, year={2021}, note={arXiv:2106.05006}}
@inproceedings{bhaskar2023ambiqt, title={Benchmarking and Improving Text-to-SQL Generation under Ambiguity}, author={Bhaskar, Adithya and Tomar, Tushar and Sathe, Ashutosh and Sarawagi, Sunita}, booktitle={EMNLP}, year={2023}, note={arXiv:2310.13659}}
@inproceedings{saparina2024ambrosia, title={AMBROSIA: A Benchmark for Parsing Ambiguous Questions into Database Queries}, author={Saparina, Irina and Lapata, Mirella}, booktitle={NeurIPS Datasets and Benchmarks}, year={2024}, note={arXiv:2406.19073}}
@article{lee2024trustsql, title={TrustSQL: Benchmarking Text-to-SQL Reliability with Penalty-Based Scoring}, author={Lee, Gyubok and Chay, Woosog and Cho, Seonhee and Choi, Edward}, journal={arXiv preprint arXiv:2403.15879}, year={2024}}
@article{zhang2024science, title={ScienceBenchmark: A Complex Real-World Benchmark for Evaluating Natural Language to SQL Systems}, author={Zhang, Yi and Deriu, Jan and Katsogiannis-Meimarakis, George and Kosten, Catherine and Koutrika, Georgia and Stockinger, Kurt}, journal={PVLDB}, volume={17}, year={2024}, note={arXiv:2306.04743}}
@article{sen2020athena, title={ATHENA++: Natural Language Querying for Complex Nested SQL Queries}, author={Sen, Jaydeep and others}, journal={PVLDB}, volume={13}, number={11}, pages={2747--2759}, year={2020}, note={introduces FIBEN}}
@inproceedings{zheng2024archer, title={Archer: A Human-Labeled Text-to-SQL Dataset with Arithmetic, Commonsense and Hypothetical Reasoning}, author={Zheng, Danna and Lapata, Mirella and Pan, Jeff Z.}, booktitle={EACL}, year={2024}, note={arXiv:2402.12554}}
@inproceedings{yu2019sparc, title={SParC: Cross-Domain Semantic Parsing in Context}, author={Yu, Tao and Zhang, Rui and Yasunaga, Michihiro and others}, booktitle={ACL}, year={2019}, note={arXiv:1906.02285}}
@inproceedings{yu2019cosql, title={CoSQL: A Conversational Text-to-SQL Challenge Towards Cross-Domain Natural Language Interfaces to Databases}, author={Yu, Tao and others}, booktitle={EMNLP}, year={2019}, note={arXiv:1909.05378}}
@article{deng2026taco, title={TACO: A Benchmark for Open-Domain Text-to-SQL with Ambiguous and Cross-Database Queries}, author={Deng, Chao and Fan, Ju and Luo, Yuyu and others}, journal={PVLDB}, volume={19}, number={6}, pages={1386--1399}, year={2026}, note={arXiv:2606.14201}}
@article{luo2025falcon, title={Falcon: A Comprehensive Chinese Text-to-SQL Benchmark for Enterprise-Grade Evaluation}, author={Luo, Wenzhen and others}, journal={arXiv preprint arXiv:2510.24762}, year={2025}}
@inproceedings{liu2026tide, title={Evaluating LLMs on Conversational Text-to-SQL under Chain Ambiguity and Intent Drift}, author={Liu, Yujia and Lin, Jiayan and others}, booktitle={EMNLP}, year={2026}, note={arXiv:2608.29543; TIDE-Bench}}
@inproceedings{kanchinadam2026samedata, title={Same Data, Different Schemas: Robustness of LLM-based Text-to-SQL}, author={Kanchinadam, Nitin and Menachery, Aditya and Deshpande, Amol}, booktitle={aiDM Workshop}, year={2026}, note={arXiv:2605.25838}}
@article{khatiwala2026forensic, title={Structural Inference in Undocumented Mobile Databases: A Reproducible Benchmark for Evaluating Agentic Reasoning in Digital Forensics}, author={Khatiwala, Jeel Piyushkumar and Patel, Divyangkumar and Xu, Weifeng}, journal={arXiv preprint arXiv:2608.21470}, year={2026}}
@article{luoma2025snails, title={SNAILS: Schema Naming Assessments for Improved LLM-Based SQL Inference}, author={Luoma, Kyle and Kumar, Arun}, journal={Proc. ACM Manag. Data (SIGMOD)}, volume={3}, number={1}, articleno={77}, year={2025}}
```
Author lists shortened to "and others" where I didn't verify the full list.

---

## 6. Query log

| # | Query / action | Where | What it turned up |
|---|---|---|---|
| 1 | EvoSchema benchmark text-to-SQL schema evolution | WebSearch | arXiv 2603.10697, PVLDB 18 page, GitHub repo |
| 2 | DriftBench PVLDB text-to-SQL database drift benchmark | WebSearch | PVLDB 19 p1818 (Liu & Borovica-Gajic); arXiv 2510.10858; **not text-to-SQL** |
| 3 | LiveSQLBench text-to-SQL benchmark BIRD team | WebSearch | BIRD-Interact paper, bird-bench site |
| 4 | BIRD-Interact benchmark interactive text-to-SQL | WebSearch | arXiv 2510.05318, ICLR 2026 |
| 5 | fetch arxiv.org/html/2603.10697 | WebFetch | EvoSchema Table 2, perturbations, FK handling, licenses |
| 6 | fetch vldb.org/pvldb/vol19/p1818-liu.pdf, then pdftotext | WebFetch + pdftotext | DriftBench definitions ("same schema S") |
| 7 | fetch arxiv.org/abs/2510.10858 | WebFetch | DriftBench preprint: no schema drift, no NL |
| 8 | "DriftBench" text-to-SQL schema drift LLM benchmark 2026 | WebSearch | No text-to-SQL DriftBench; found Same-Data-Different-Schemas, TIDE, NL2SQLBench |
| 9 | fetch arxiv.org/abs/1809.08887 | WebFetch | Spider abstract numbers |
| 10 | fetch yale-lily.github.io/spider | WebFetch | download link, CC BY-SA 4.0, test-suite metric, deprecation |
| 11 | fetch bird-bench.github.io | WebFetch | BIRD stats, dev/train URLs, license, Critic/Interact/LiveSQLBench news |
| 12 | HEAD requests on BIRD dev/train zips and Spider Drive file | curl | sizes (§4) |
| 13 | fetch arxiv.org/abs/2305.03111 | WebFetch | BIRD abstract |
| 14 | BIRD benchmark train dev test split 9428 1534 1789 databases 69 11 15 | WebSearch | split confirmed; LearNAT 425 failing train SQLs; dev-1106 |
| 15 | Batch PDF download of 24 arXiv papers + pdftotext + grep | curl/arXiv | primary text for all rows |
| 16 | arXiv API id_list query (venues/comments) | export.arxiv.org | venues for 24 papers |
| 17 | fetch github.com/xlang-ai/Spider2 | WebFetch | variant sizes, update log, MIT |
| 18 | fetch livesqlbench.ai (x2) | WebFetch | versions, Business Rule Drift, no FK mention |
| 19 | fetch HF birdsql/livesqlbench-base-lite | WebFetch | files, license inconsistency, gated GT |
| 20 | FIBEN financial benchmark ATHENA++ VLDB 2020 | WebSearch | PVLDB 13 paper; repo snippet (FK-PK DDL) |
| 21 | curl vldb.org/pvldb/vol13/p2747-sen.pdf; GitHub API/WebFetch IBM/fiben-benchmark | curl / WebFetch | 300 Q, 152 tables; **repo 404** |
| 22 | text-to-SQL benchmark long-term memory multi-session agent database 2026 | WebSearch (extended) | MERIT, MEM-SQL, AgentSM: methods, no benchmark |
| 23 | text-to-SQL benchmark missing foreign keys undocumented schema implicit join discovery | WebSearch (extended) | BEAVER, TACO, Falcon, forensic undocumented DBs, schema-free query-log paper |
| 24 | text-to-SQL benchmark schema evolution over time versions migrations timeline 2025 2026 | WebSearch (extended) | only EvoSchema; no timeline benchmark |
| 25 | PDF download of TACO, forensic, Falcon, schema-free, RBAC, MERIT, MEM-SQL | curl/arXiv | abstracts/claims in §1–2 |
| 26 | SNAILS schema naming naturalness text-to-SQL SIGMOD | WebSearch | SIGMOD 2025 paper and repo |
| 27 | Spider BIRD "foreign keys removed" OR "without foreign keys" variant | WebSearch | **no FK-stripped variant found** |
| 28 | BIRD databases missing foreign key constraints fraction | WebSearch | no published fraction, so computed ourselves (§4) |
| 29 | Remote-zip listing/extraction of BIRD dev.zip; full download of spider_data.zip; fkstats.py | Python / curl | [computed] FK stats |
