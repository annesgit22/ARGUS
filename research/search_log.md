# Search log

Every literature query run for this study, merged from the "Queries" sections of `research/lit/*.md` (one Phase-2 agent per area, a–g). Columns as logged by each agent: typically # / query / where it was run / what it turned up. Areas: a=schema discovery, b=memory, c=schema evolution, d=semantic layers (partial), e=verification, f=benchmarks, g=industry.

Also run directly by the lead (Claude): connectivity/download checks for Spider (Google Drive id 1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J) and BIRD dev (bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip); repo greps listed in 01_codebase_audit.md.

**Gap in this log:** area d (semantic layers) stopped on an API rate limit before writing its query log, so its queries are **not recorded**. Its Auto Ontology findings are cited from the repo, docs and code paths named in `lit/d_semantic_layers.md`. Academic semantic-layer / OBDA search is marked "not checked".

Counts: a 42, b 30, c 38, d 0 (lost), e 26, f 29, g 24.

| Area | Logged entry |
|---|---|
| a | 1 — arxiv.org/abs/2603.23050 — WebFetch (arXiv) — DBAutoDoc verified; ID correct |
| a | 2 — arxiv.org/abs/2603.07278 — WebFetch (arXiv) — LLM-FK verified; ID correct |
| a | 3 — SchemaGraphSQL EACL 2026 Findings — WebSearch — ACL Anthology 2026.findings-eacl.134; arXiv 2505.18363 |
| a | 4 — github.com/NVIDIA/auto-ontology — WebFetch + GitHub API (curl) — Repo verified (created 2026-04-27, Apache-2.0); README and docs/architecture.md read |
| a | 5 — arxiv.org/html/2603.23050 — WebFetch — DBAutoDoc full text |
| a | 6 — arxiv.org/html/2603.07278 — WebFetch — LLM-FK full text |
| a | 7 — arxiv.org/html/2505.18363 — WebFetch — SchemaGraphSQL v1 (BIRD only; no joinability step) |
| a | 8 — aclanthology.org/2026.findings-eacl.134.pdf — WebFetch + pdftotext — EACL version: Spider 2.0-Lite, App. E LLM FK inference, Limitation section |
| a | 9 — Zhang Hadjieleftheriou Ooi Srivastava "On multi-column foreign key discovery" PVLDB 2010 — WebSearch — Verified PVLDB 3(1); PDF links |
| a | 10 — Rostin Albrecht Bauckmann Naumann Leser "A machine learning approach to foreign key discovery" WebDB 2009 — WebSearch — Verified; HPI PDF |
| a | 11 — HoPF holistic primary key foreign key detection Jiang Naumann 2020 Knowledge and Information Systems — WebSearch — Venue is actually JIIS, not KAIS; also surfaced arXiv 2603.04176 |
| a | 12 — BINDER ... Papenbrock 2015; FAIDA Kruse 2017; MIND De Marchi — WebSearch — BINDER verified; FAIDA and MIND partial |
| a | 13 — LLM foreign key discovery undocumented database 2025 arXiv — WebSearch (extended) — Nexus 2602.08186, Exec. Schema Contracts 2606.05415, Spec-Driven Reconstruction 2609.13929, CoddLLM |
| a | 14 — text-to-SQL missing foreign keys join path inference schema linking 2025 2026 — WebSearch (extended) — EviLink 2605.29670, EDBT 2026 schema-linking analysis, X-SQL, vendor blogs |
| a | 15 — arxiv abs 2602.08186 / 2603.04176 / 2606.05415 / 2609.13929 / 2605.29670 — WebFetch (arXiv) — Abstracts verified for all five |
| a | 16 — arxiv.org/html/2602.08186 — WebFetch — Nexus full text |
| a | 17 — arxiv.org/html/2603.04176 — WebFetch — Tursio join inference full text |
| a | 18 — api.semanticscholar.org .../arXiv:{2603.23050, 2603.07278, 2505.18363, 2602.08186, 2603.04176}/citations — Semantic Scholar API — DBAutoDoc: the first call hit HTTP 429; the retry returned an empty citation list (0 forward citations indexed as of 2026-12-10). LLM-FK: FRUCT 2026 paper, DW-Bench. SchemaGraphSQL: BASIL-W, JoinGR, MDB-Link, Schema-First Retrieval, Neurosymbolic Join Resolution, surveys, SQL3M, KADP-SQL. Nexus: Tursio paper. Tursio: Context Flywheel (2611.40842) |
| a | 19 — "Neurosymbolic Join Resolution for Enterprise Text-to-SQL" — WebSearch + PDF (pdftotext) — CEUR Vol-4293 paper 60 (SEMANTiCS 2026); full text read |
| a | 20 — "Identification of Relationships in Relational Databases Using Large Language Models" FRUCT 2026 — WebSearch — Not found (UNVERIFIED). Surfaced ColRel 2608.26750 and "On the Limitations of LLMs for Conceptual Database Modeling" 2605.11986 |
| a | 21 — arxiv abs 2610.01064 (JoinGR), 2604.18964 (DW-Bench), 2608.26750 (ColRel) — WebFetch (arXiv) — Abstracts verified |
| a | 22 — LLM automatic column description generation database schema documentation text-to-SQL arXiv — WebSearch — Wretblad et al. 2408.04691; Gao & Luo 2502.20657 |
| a | 23 — Auto-BI Lin He Chaudhuri SIGMOD 2023 ... — WebSearch — Venue is actually PVLDB 16(10) 2023, not SIGMOD |
| a | 24 — Aurum ... ICDE 2018; JOSIE ... SIGMOD 2019 — WebSearch — Both verified; also WarpGate |
| a | 25 — Starmie ... PVLDB 2023; DeepJoin ... PVLDB 2023 — WebSearch — Both verified; also OmniMatch |
| a | 26 — Bauckmann ... SPIDER ICDE 2007; De Marchi ... JIIS 2009 — WebSearch — Both verified |
| a | 27 — Chen Chen Wang "Fast foreign-key detection in Microsoft SQL Server PowerPivot for Excel" PVLDB 2014 — WebSearch — Authors are actually Chen, Narasayya, Chaudhuri |
| a | 28 — Kayali Chorus ... PVLDB 2024 join discovery — WebSearch — CHORUS verified (arXiv 2306.09610) |
| a | 29 — "In-depth Analysis of LLM-based Schema Linking" EDBT 2026 authors — WebSearch, then openproceedings PDF + pdftotext — Search failed; PDF gave authors and FK-path findings |
| a | 30 — arxiv abs 2502.20657, 2408.04691 — WebFetch — Abstracts verified |
| a | 31 — spurious accidental inclusion dependencies integer surrogate keys foreign key discovery false positives — WebSearch — Rostin, HoPF, RED2Hunt 2503.20593, pointer to Koehler & Link 2025 |
| a | 32 — Koehler Link 2025 foreign key inclusion dependency discovery — WebSearch, then vldb.org PDF — PVLDB 18(12) demo; full text read |
| a | 33 — incremental foreign key inclusion dependency discovery dynamic data schema changes — WebSearch — Shaabani & Meinel SSDBM 2017, DAPD 2018; DynFD; EAIFD 2601.16025 |
| a | 34 — text-to-SQL agent persistent memory schema drift invalidation inferred joins 2026 — WebSearch (extended) — MEM-SQL 2611.18338 (snippet only), schema-grounded memory 2604.27906, blogs; no system combining all four |
| a | 35 — comp.nus.edu.sg/~ooibc/vldb10-pkfk.pdf, then the VLDB 2010 proceedings mirror R72.pdf — curl + pdftotext — First URL was not a PDF; mirror gave the full Zhang 2010 text |
| a | 36 — HPI WebDB09_crc.pdf — curl + pdftotext — Rostin 2009 full text |
| a | 37 — Shaabani Meinel "Incremental discovery of inclusion dependencies" SSDBM 2017; CIKM 2018 S-indd — WebSearch — SSDBM 2017 verified; CIKM 2018 not verified |
| a | 38 — Kruse ... "Fast approximate discovery of inclusion dependencies" BTW 2017 — WebSearch — FAIDA verified (LNI P-265: 207-226) |
| a | 39 — dblp search API for BINDER and SchemaPile — curl, WebFetch — Blocked (bot protection / non-JSON); BINDER authors then verified from the HPI PDF title page; SchemaPile not verified |
| a | 40 — foreign key discovery schema evolution re-discovery incremental LLM text-to-SQL undeclared relationships 2026 arXiv — WebSearch (extended) — "Same Data, Different Schemas" 2605.25838, "Text-to-SQL Friendly Logical Database Design" 2606.03145, EvoSchema 2603.10697 (pointer), RoboPhD 2601.01126; no incremental FK re-discovery work found |
| a | 41 — arxiv abs 2606.03145 — WebFetch — Abstract read; no FK-inference method described in the abstract |
| a | 42 — HPI 2015_papenbrock_divide.pdf — curl + pdftotext — BINDER authors and Sec. 1 "metadata become quickly out-of-date" quote |
| b | 1 — arxiv.org/abs/2611.18338 — WebFetch — MEM-SQL verified (title, authors, 13 Nov 2026) |
| b | 2 — arxiv.org/abs/2601.15709 — WebFetch — AgentSM verified |
| b | 3 — arxiv.org/abs/2608.12338 — WebFetch — SDAM verified; date stamp "3 Jun 2026" conflicts with the 2608 ID |
| b | 4 — arxiv.org/abs/2608.06950 — WebFetch — MIRA verified |
| b | 5 — arxiv.org/html/2611.18338 — WebFetch — MEM-SQL full text; schema-drift limitation quote confirmed |
| b | 6 — arxiv.org/html/2608.12338 (×2) — WebFetch — SDAM full text; schema anchor, S_anchor ⊆ S filter, additive updates |
| b | 7 — arxiv.org/html/2601.15709 — WebFetch — AgentSM full text |
| b | 8 — arxiv.org/html/2608.06950(v1) — WebFetch (timeout / blocked) → curl — MIRA full text; static schema and data assumption quoted |
| b | 9 — api.semanticscholar.org …/arXiv:{2611.18338, 2608.12338, 2601.15709, 2608.06950}/citations — curl (429 retries) — AgentSM: 17 citers (LCG, MEM-SQL, Persistent Discovery Context, Crystallization, MOSS, SSGM, …). SDAM and MIRA: only MEM-SQL. MEM-SQL: 0 |
| b | 10 — arxiv.org/abs/{2611.20976, 2609.02129, 2608.07213, 2603.11768} — WebFetch — LCG, Persistent Discovery Context, Crystallization, SSGM abstracts |
| b | 11 — arxiv.org/html/{2611.20976, 2608.07213, 2609.02129}v1 — curl — LCG full text; Crystallization and Discovery Context partial |
| b | 12 — "text-to-SQL memory schema evolution invalidation stale examples" — WebSearch (extended) — SDAM, EvoSQL, Crystallization, practitioner blog; no direct hit |
| b | 13 — "semantic cache NL2SQL LLM query cache invalidation schema change" — WebSearch (extended) — OLAP semantic cache (2602.19811), SQL Query Engine (2604.16511), RedParrot, GitHub PR on schema-versioned cache |
| b | 14 — "continual learning text-to-SQL lifelong arXiv" — WebSearch — 2211.11226 (AAAI'23), LECSP 2412.07246, Cook et al. 2511.10674, LPE-SQL 2411.13244, LCG |
| b | 15 — "LLM agent memory outdated stale memory conflict update benchmark 2025 2026 arXiv" — WebSearch (extended) — STALE, Supersede, Memory Trust Gap, TEPA, StateAuditor, **StaleWorld/DCM (2611.40585)** |
| b | 16 — arxiv.org/html/{2611.40585, 2602.19811, 2607.20489, 2604.16511, 2605.06527, 2608.07429} — curl — DCM full; others partial |
| b | 17 — export.arxiv.org API id_list (14 IDs: RubikSQL, Tk-Boost, Cook, LPE-SQL, ReFoRCE, Spider 2.0, MemGPT, A-MEM, Mem0, eTAMP, MOSS, Memory Trust Gap, Supersede, StateAuditor) — curl — Metadata and abstracts verified |
| b | 18 — arxiv.org/html/{2508.17590, 2602.13521, 2511.10674, 2411.13244, 2502.00675}; keyword grep (schema change / evolv / stale / outdated / deprecat / invalidat / Limitation) — curl + grep — Cook "outdated schema knowledge" quote; RubikSQL life-cycle fields and assumption; nothing in Tk-Boost, LPE-SQL or ReFoRCE |
| b | 19 — "\"schema drift\" OR \"schema evolution\" text-to-SQL benchmark LLM 2026" — WebSearch (extended) — StructHallu-Drift, EvoSchema (ResearchGate), Same Data Different Schemas, TIDE-Bench |
| b | 20 — "VAIL agent memory executable live-environment check \"retrieval authorizes inspection, not use\"" — WebSearch — VAIL not located; found Environment-Probing Curation (2609.11060) |
| b | 21 — "self-evolving text-to-SQL agent experience memory 2026 arXiv skill library database agent" — WebSearch — RoboPhD, MERIT (2606.00547), ExpeSQL, AutoSkill |
| b | 22 — "PACMI provenance memory invalidation LLM agent arXiv" — WebSearch — PACMI (2610.05732), Invalidation Contracts (2609.00243), Memory Descendant Repair (2611.35443) |
| b | 23 — export.arxiv.org API (2610.05732, 2609.00243, 2611.35443, 2606.00547, 2609.11060, 2601.01126, 2605.25838) — curl — Metadata and abstracts |
| b | 24 — arxiv.org/html/{2609.11060, 2609.00243, 2610.05732} — curl — Environment-Probing and Invalidation Contracts partial; PACMI downloaded but not read (abstract only) |
| b | 25 — arxiv.org/html/2606.05661 (CL-Bench; found via a reference in 2609.11060) — curl — CL-Bench DB-exploration schema_drift migration details |
| b | 26 — Semantic Scholar: references of MEM-SQL and SDAM; citations of LCG and DCM — curl — MEM-SQL refs → BIRD-History, MaP-SQL, Memo-SQL, MERIT, SimpleMem, MemOS, GPT Semantic Cache. SDAM refs → ACE, ExpeL, KB construction. LCG and DCM: 0 citers yet |
| b | 27 — export.arxiv.org API (2608.29345, 2609.00834, 2601.10011, 2510.26495) + arxiv.org/html/2608.29345 — curl — BIRD-History limitations; MaP-SQL, Memo-SQL, DySQL-Bench abstracts |
| b | 28 — arxiv.org/html/2504.19413 — curl — Mem0 ADD/UPDATE/DELETE/NOOP confirmed |
| b | 29 — "TailorSQL query workload history text-to-SQL Vaidya 2025" + arxiv.org/html/2505.23039v1 — WebSearch + curl — TailorSQL periodic rebuild and bandit abstention quotes verified |
| b | 30 — export.arxiv.org API (2608.22830, 2604.22758, 2603.11768) — curl — Beyond the Harness, RedParrot, SSGM abstracts |
| c | 1 — EvoSchema text-to-SQL schema evolution benchmark arXiv — WebSearch — arXiv:2603.10697 and the PVLDB 18 page; confirmed both IDs |
| c | 2 — EvoAgent-SQL Symmetry MDPI 2026 schema — WebSearch — Not found by search; EvolSQL, EvoOntology (2609.15779) |
| c | 3 — DriftBench PVLDB text-to-SQL drift benchmark — WebSearch — PVLDB vol19 p1818 (Liu & Borovica-Gajic); arXiv:2510.10858 |
| c | 4 — https://arxiv.org/html/2603.10697 — WebFetch — EvoSchema full text |
| c | 5 — https://doi.org/10.3390/sym18050792 -> mdpi.com/2073-8994/18/5/792 (+ /htm) — WebFetch — EvoAgent-SQL verified; full HTML read |
| c | 6 — https://www.vldb.org/pvldb/vol19/p1818-liu.pdf — WebFetch + pdftotext — DriftBench PVLDB full text |
| c | 7 — text-to-SQL schema evolution LLM 2026 — WebSearch (extended) — Same Data Different Schemas (2605.25838), TRUST-SQL, EvoSQL, DexterSQL |
| c | 8 — "schema drift" text-to-SQL LLM agent memory invalidation — WebSearch — Invalidation Contracts (2609.00243), SDAM (2608.12338), memory survey (2603.07670), AgentSM |
| c | 9 — continual learning text-to-SQL database changes arXiv — WebSearch — JPMC continual learning (2511.10674), LECSP (2412.07246), "Learn from Yesterday" (2211.11226) |
| c | 10 — api.semanticscholar.org citations for arXiv:2603.10697 and DOI 10.14778/3748191.3748222 — WebFetch (blocked) then curl — arXiv ID returned 429; the DOI gave 13 citing papers (SynthCorp, Credit Without Context, TrustDABench, TRUST-SQL, IEEE IS 2026 schema-evolution agents, etc.) |
| c | 11 — arXiv PDFs batch (2605.25838, 2608.12338, 2609.00243, 2603.07670, 2511.10674, 2609.15779, 2608.24145, 2601.15709, 2603.16448) — curl + pdftotext — Full texts for reading and grepping |
| c | 12 — text-to-SQL benchmark evolving database schema changes over time timeline questions — WebSearch (extended) — DySQL-Bench, LiveSQLBench, SQL-Zero; no timeline benchmark |
| c | 13 — LLM database schema migration evolution query rewriting 2025 2026 arXiv — WebSearch — SQL-Exchange (PVLDB 19(6)), LITHE, GenRewrite, LLM-R2 |
| c | 14 — text-to-SQL data drift value distribution shift robustness database content changes — WebSearch — Oracle NL2SQL robustness (2603.17017), Dr.Spider, confidence under shift (2501.09527) |
| c | 15 — arXiv PDFs batch (2603.17017, 2606.03145, 2508.07087, 2301.08881, 2106.01065, 2010.12773, 2212.09994, 2402.08349, 2510.10858, DySQL ACL PDF) — curl + pdftotext — Texts for numbers and venues |
| c | 16 — LiveSQLBench BIRD live text-to-SQL benchmark versions schema evolution knowledge base — WebSearch, then raw GitHub README — "Business Rule Drift" in LiveSQLBench-Large-v1 |
| c | 17 — PRISM++ schema modification operators query rewriting Curino schema evolution — WebSearch — PRISM 2008, PRISM++ PVLDB 4, VLDB J 2013 |
| c | 18 — CoDEL schema evolution language Herrmann bidirectional database evolution — WebSearch — CoDEL (ADBIS 2015), BiDEL/InVerDa (1608.05564) |
| c | 19 — Semantic Scholar citations for arXiv:2510.10858, DOI 10.14778/3811243.3811254, 2605.25838, 2609.00243, 2511.10674, 2603.10697 — curl — New: When Evidence Changes (2610.03902), Living Context Graphs (2611.20976), MEM-SQL (2611.18338), Redbench, DecayBench; same EvoSchema list |
| c | 20 — arXiv PDFs (2610.03902, 2611.20976, 2611.18338, 2612.11688, 2611.14765) — curl + pdftotext — Full texts; SynthCorp schema-drift calendar |
| c | 21 — arXiv PDFs (2605.06527 STALE, 2609.03340 PlanFence) — curl + pdftotext — Adjacent memory-staleness work |
| c | 22 — "LLM-Augmented Data Engineering Agents for Schema Evolution Handling in Streaming and Batch Pipelines" — WebSearch + Crossref API — Metadata only (IEEE IS 2026); found 2512.23737 (Agentic Cloud Data Engineering) |
| c | 23 — temporal text-to-SQL benchmark versioned database natural language interface time-travel queries — WebSearch — TDBench (2508.02045), EMNLP'22 temporal NLIDB, TPC-BiH; nothing pairs NL with schema versions |
| c | 24 — Kohita "Exploring database normalization effects on SQL generation" CIKM 2025 — WebSearch — arXiv:2510.01989, CIKM 2025 |
| c | 25 — arXiv:2512.23737 PDF — curl + pdftotext — Schema Agent in ETL pipelines |
| c | 26 — PostgreSQL plan cache invalidation DDL relcache invalidation dependency tracking cached plans — WebSearch — plancache.c / inval.c; pgsql-hackers race reports |
| c | 27 — view maintenance under schema changes EVE evolvable view environment Rundensteiner view synchronization — WebSearch — EVE (TKDE 2002), SIGMOD'99 demo |
| c | 28 — schema mapping adaptation evolution Velegrakis Miller Popa "Mapping adaptation under evolving schemas" VLDB 2003 — WebSearch — ToMAS, VLDB 2003, pp. 584-595; VLDB J 2004 follow-up |
| c | 29 — arXiv API: all:schema AND all:evolution AND all:text-to-SQL — export.arxiv.org API — 8 hits: SDAM, Rose-SQL, EvoSchema, EvolSQL, RoboPhD... (no new schema-evolution Text-to-SQL) |
| c | 30 — arXiv API: abs:"schema drift" AND abs:SQL — export.arxiv.org API — 1 hit: post-graph-rag (2612.14093); "schema drift" there means KG ontology defects, not DB schema |
| c | 31 — arXiv API: abs:"schema change" AND abs:SQL AND abs:LLM — export.arxiv.org API — WarehouseReliabilityBench (2608.09254), Same Data, EvoSchema |
| c | 32 — arXiv API: abs:continual AND abs:"text-to-SQL" — export.arxiv.org API — 36 hits; relevant: LCG (2611.20976); others are not about change |
| c | 33 — arXiv API: abs:"database migration" AND abs:LLM — export.arxiv.org API — Oracle->PG migration, SQL2SQLBench, SQL Query Engine (2604.16511) |
| c | 34 — arXiv API: abs:"schema evolution" AND abs:"large language" — export.arxiv.org API — Coffer, AgentCAT, Compound Schema Registry (not relevant) |
| c | 35 — arXiv PDFs (2612.14093, 2608.09254, 2604.16511) — curl + pdftotext — **SQL Query Engine names DDL-event invalidation as future work**; WRB schema-drift stratum |
| c | 36 — text-to-SQL value retrieval index stale database content updates incremental refresh LSH CHESS new categorical values — WebSearch — CHESS, DeepEye-SQL, survey 2408.05109 (index-maintenance quote, then verified in its PDF) |
| c | 37 — "DecayBench" drift detection benchmark Mathematics MDPI 2026 — WebSearch — Not located by search (exists only as a Semantic Scholar record, doi:10.3390/math14173045); not read |
| c | 38 — arXiv API id_list for venue comments (2106.01065, 2010.12773, 2212.09994, 2402.08349, 2510.10858) — export.arxiv.org API — ACL 2021, NAACL 2021, ACL 2022 confirmed |
| e | 1 — TrustSQL benchmark reliable text-to-SQL abstention — WebSearch — TrustSQL arXiv:2403.15879 |
| e | 2 — "Verifying Text-to-SQL Queries under Changing Business Semantics" — WebSearch — arXiv:2610.41090 (valid); SpotIt |
| e | 3 — abs/2610.41090; html/2610.41090 — WebFetch, curl — Seed metadata and full text |
| e | 4 — html/2403.15879v6 — WebFetch — TrustSQL full text |
| e | 5 — text-to-SQL selective prediction abstention calibration confidence LLM 2025 — WebSearch — 2501.09527, 2607.06799, 2508.14056; misattributed "Somov & Tutubalina SIGMOD" |
| e | 6 — calibration of text-to-SQL confidence "know when" SQL generation uncertainty — WebSearch — 2411.16742, 2505.23804 |
| e | 7 — Somov Tutubalina "Reliable text-to-SQL with adaptive abstention" SIGMOD — WebSearch — Corrected: RTS is by Chen, Chen, Koudas, Yu |
| e | 8 — TrustSQL Lee Chay Cho Choi ICLR 2025 penalty-based scoring — WebSearch — No venue confirmation |
| e | 9 — DIY assessing correctness NL2SQL Narechania IUI 2021 — WebSearch — DIY metadata; Ning TiiS |
| e | 10 — user study explanations help users detect errors text-to-SQL 2024 2025 — WebSearch — Rai et al. 2410.16283; SQLucid; STEPS |
| e | 11 — SQLucid UIST 2024 ... — WebSearch — SQLucid metadata |
| e | 12 — human-centered text-to-SQL trust verification user study 2025 ... — WebSearch — Ipeirotis & Zheng 2511.14718; 2511.13907 |
| e | 13 — Ning empirical study NL interfaces SQL user study ... — WebSearch — Ning et al. IUI 2023 / TiiS 2024 |
| e | 14 — AmbiSQL ambiguity text-to-SQL interactive clarification arXiv — WebSearch — AmbiSQL, EIG disambiguation, PleaSQLarify, BIRD-INTERACT |
| e | 15 — AMBROSIA ...; PRACTIQ ... — WebSearch — Both benchmarks |
| e | 16 — text-to-SQL missing foreign keys join path uncertainty confidence undocumented database (extended) — WebSearch — CORE-T, EviLink, DexterSQL, vendor blogs; no join-confidence abstention |
| e | 17 — text-to-SQL schema evolution drift robustness confidence abstention evolving database 2025 2026 (extended) — WebSearch — EvoSchema; Same Data, Different Schemas; TRUST-SQL (2603.16448, not checked) |
| e | 18 — text-to-SQL reward model verifier process reward ... Reward-SQL — WebSearch — Reward-SQL; Graph-Reward-SQL (not checked) |
| e | 19 — arXiv API id_list (two batches, 32 IDs) — export.arxiv.org — Metadata and abstracts for section B |
| e | 20 — ReFoRCE text-to-SQL agent ... Spider 2.0 — WebSearch — ReFoRCE versions |
| e | 21 — arXiv 2026 text-to-SQL abstention unanswerable detection confidence "abstain" schema linking evidence (extended) — WebSearch — Sentinel, LatentRefusal, PremiseSQL, Query Carefully, conformal-oracle paper |
| e | 22 — text-to-SQL explanation provenance decision trace auditability enterprise trust 2026 arXiv (extended) — WebSearch — TraceSQL, SPC, ScenarioBench, survey 2611.00171 |
| e | 23 — openreview TrustSQL "Benchmarking Text-to-SQL Reliability" accepted — WebSearch — No acceptance record found |
| e | 24 — text-to-SQL inferred joins inclusion dependency confidence verification abstain undeclared foreign keys LLM (extended) — WebSearch — 2606.03145; 2608.07946 (SNIPPET, not checked); EDBT'26 schema-linking analysis (not checked); no inferred-join abstention work |
| e | 25 — Semantic Scholar /paper/arXiv:{2403.15879, 2501.10858, 2411.16742, 2410.11076, 2409.06178}/citations — api.semanticscholar.org — **FAILED (HTTP 429)**; citation chase not checked |
| e | 26 — Full-text downloads: arxiv.org/html/{2603.10697, 2607.06799, 2411.16742, 2505.23804, 2508.14056, 2511.14718, 2410.11076, 2608.17795, 2610.04156, 2610.22158}; pdf/2608.16663 — curl + local text extraction — Full reads in section 2A |
| f | 1 — EvoSchema benchmark text-to-SQL schema evolution — WebSearch — arXiv 2603.10697, PVLDB 18 page, GitHub repo |
| f | 2 — DriftBench PVLDB text-to-SQL database drift benchmark — WebSearch — PVLDB 19 p1818 (Liu & Borovica-Gajic); arXiv 2510.10858; **not text-to-SQL** |
| f | 3 — LiveSQLBench text-to-SQL benchmark BIRD team — WebSearch — BIRD-Interact paper, bird-bench site |
| f | 4 — BIRD-Interact benchmark interactive text-to-SQL — WebSearch — arXiv 2510.05318, ICLR 2026 |
| f | 5 — fetch arxiv.org/html/2603.10697 — WebFetch — EvoSchema Table 2, perturbations, FK handling, licenses |
| f | 6 — fetch vldb.org/pvldb/vol19/p1818-liu.pdf, then pdftotext — WebFetch + pdftotext — DriftBench definitions ("same schema S") |
| f | 7 — fetch arxiv.org/abs/2510.10858 — WebFetch — DriftBench preprint: no schema drift, no NL |
| f | 8 — "DriftBench" text-to-SQL schema drift LLM benchmark 2026 — WebSearch — No text-to-SQL DriftBench; found Same-Data-Different-Schemas, TIDE, NL2SQLBench |
| f | 9 — fetch arxiv.org/abs/1809.08887 — WebFetch — Spider abstract numbers |
| f | 10 — fetch yale-lily.github.io/spider — WebFetch — download link, CC BY-SA 4.0, test-suite metric, deprecation |
| f | 11 — fetch bird-bench.github.io — WebFetch — BIRD stats, dev/train URLs, license, Critic/Interact/LiveSQLBench news |
| f | 12 — HEAD requests on BIRD dev/train zips and Spider Drive file — curl — sizes (§4) |
| f | 13 — fetch arxiv.org/abs/2305.03111 — WebFetch — BIRD abstract |
| f | 14 — BIRD benchmark train dev test split 9428 1534 1789 databases 69 11 15 — WebSearch — split confirmed; LearNAT 425 failing train SQLs; dev-1106 |
| f | 15 — Batch PDF download of 24 arXiv papers + pdftotext + grep — curl/arXiv — primary text for all rows |
| f | 16 — arXiv API id_list query (venues/comments) — export.arxiv.org — venues for 24 papers |
| f | 17 — fetch github.com/xlang-ai/Spider2 — WebFetch — variant sizes, update log, MIT |
| f | 18 — fetch livesqlbench.ai (x2) — WebFetch — versions, Business Rule Drift, no FK mention |
| f | 19 — fetch HF birdsql/livesqlbench-base-lite — WebFetch — files, license inconsistency, gated GT |
| f | 20 — FIBEN financial benchmark ATHENA++ VLDB 2020 — WebSearch — PVLDB 13 paper; repo snippet (FK-PK DDL) |
| f | 21 — curl vldb.org/pvldb/vol13/p2747-sen.pdf; GitHub API/WebFetch IBM/fiben-benchmark — curl / WebFetch — 300 Q, 152 tables; **repo 404** |
| f | 22 — text-to-SQL benchmark long-term memory multi-session agent database 2026 — WebSearch (extended) — MERIT, MEM-SQL, AgentSM: methods, no benchmark |
| f | 23 — text-to-SQL benchmark missing foreign keys undocumented schema implicit join discovery — WebSearch (extended) — BEAVER, TACO, Falcon, forensic undocumented DBs, schema-free query-log paper |
| f | 24 — text-to-SQL benchmark schema evolution over time versions migrations timeline 2025 2026 — WebSearch (extended) — only EvoSchema; no timeline benchmark |
| f | 25 — PDF download of TACO, forensic, Falcon, schema-free, RBAC, MERIT, MEM-SQL — curl/arXiv — abstracts/claims in §1–2 |
| f | 26 — SNAILS schema naming naturalness text-to-SQL SIGMOD — WebSearch — SIGMOD 2025 paper and repo |
| f | 27 — Spider BIRD "foreign keys removed" OR "without foreign keys" variant — WebSearch — **no FK-stripped variant found** |
| f | 28 — BIRD databases missing foreign key constraints fraction — WebSearch — no published fraction, so computed ourselves (§4) |
| f | 29 — Remote-zip listing/extraction of BIRD dev.zip; full download of spider_data.zip; fkstats.py — Python / curl — [computed] FK stats |
| g | 1 — fetch github.com/NVIDIA/auto-ontology — GitHub README — FK-candidate inference confirmed by data; certified SQL attributes; check_answerable; no drift handling documented |
| g | 2 — fetch docs.snowflake.com …/cortex-analyst/semantic-model-spec — Snowflake docs — Page now redirects conceptually to semantic views; little detail |
| g | 3 — fetch …/views-semantic/semantic-view-yaml-spec — Snowflake docs — relationships, inferred relationship type, verified_queries fields |
| g | 4 — fetch …/snowflake-cortex/cortex-analyst — Snowflake docs — rationale, multi-turn limits; no schema-change guidance |
| g | 5 — WebSearch "Snowflake Cortex Analyst verified query repository suggestions semantic view autopilot" — web — VQR, suggestions, Autopilot pages |
| g | 6 — fetch …/cortex-analyst/verified-query-repository — Snowflake docs — VQR usage, confidence field |
| g | 7 — fetch …/views-semantic/autopilot — Snowflake docs — relationship inference from queries/metadata/history |
| g | 8 — fetch …/views-semantic/verified-query-suggestions — Snowflake docs — suggestion types; nothing on staleness/drift |
| g | 9 — fetch docs.databricks.com/aws/en/genie/best-practices — Databricks docs — UC descriptions critical; 50-table limit; ≤5 recommended |
| g | 10 — fetch …/genie/trusted-assets — Databricks docs — stub page pointing to tune-quality |
| g | 11 — WebSearch "Databricks Genie join relationships primary key foreign key Unity Catalog knowledge store trusted asset" — web — PK/FK, knowledge store, metric-view relationships, Genie Ontology blog |
| g | 12 — fetch …/genie-agents/tune-quality — Databricks docs — trusted assets definition; PK/FK auto-saved as join relationships |
| g | 13 — fetch databricks.com/blog/how-build-production-ready-genie-spaces… — Databricks blog — first attempt ECONNRESET; retry succeeded, giving trust and maintenance lessons |
| g | 14 — fetch learn.microsoft.com/…/azure/databricks/genie/troubleshooting — MS Learn — 404 |
| g | 15 — fetch docs.databricks.com/aws/en/genie/troubleshooting — Databricks docs — incorrect-join fixes (declare FK / knowledge store / pre-join view) |
| g | 16 — fetch …/comments/ai-comments — Databricks docs — AI comments from schema/col names; human review required |
| g | 17 — fetch …/genie/ (overview) — Databricks docs — Genie Ontology mention |
| g | 18 — fetch databricks.com/blog/operationalizing-genie-ontology-your-data-stack — Databricks blog — explicit "Drift can occur..." quote; org-process remedy |
| g | 19 — fetch docs.getdbt.com/…/sl-faqs — dbt docs — entities-based joins; CI validation |
| g | 20 — WebSearch "dbt semantic layer LLM natural language benchmark text-to-SQL accuracy blog MetricFlow MCP" — web — dbt 2026 benchmark blog; arXiv 2604.25149 (not verified) |
| g | 21 — fetch docs.getdbt.com/blog/semantic-layer-vs-text-to-sql-2026 — dbt blog — accuracy numbers; failure-mode quotes; entity-hop limit |
| g | 22 — fetch docs.getdbt.com/docs/build/join-logic — dbt docs — 2-hop limit; fan-out disallowed; explain-based validation |
| g | 23 — fetch cloud.google.com/gemini/docs/conversational-analytics-api/overview — Google docs — 301 redirect to docs.cloud.google.com |
| g | 24 — WebSearch "BigQuery conversational analytics data agent authored context relationships join verified queries documentation" — web — CA overview; verified queries (formerly golden queries); codelab |
