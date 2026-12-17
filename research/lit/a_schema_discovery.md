# Area (a): Schema discovery on undocumented DBs and implicit FK / join-path inference

Compiled 2026-12-10 for the ARGUS gap study. Work in progress; updated incrementally.

## 1. Seed verification

| Seed | Exists? | Real title | Authors | Venue | Year | Link |
|---|---|---|---|---|---|---|
| DBAutoDoc (arXiv 2603.23050) | Yes, ID correct | DBAutoDoc: Automated Discovery and Documentation of Undocumented Database Schemas via Statistical Analysis and Iterative LLM Refinement | Amith Nagarajan, Thomas Altman | arXiv preprint (cs.DB, cs.AI); no venue listed | 2026 (v1 24 Mar 2026) | https://arxiv.org/abs/2603.23050 |
| LLM-FK (arXiv 2603.07278) | Yes, ID correct | LLM-FK: Multi-Agent LLM Reasoning for Foreign Key Detection in Large-Scale Complex Databases | Zijian Tang, Ying Zhang, Sibo Cai, Ruoxuan Wang | arXiv preprint; no venue listed (28 pp.) | 2026 (v1 7 Mar 2026) | https://arxiv.org/abs/2603.07278 |
| SchemaGraphSQL (EACL 2026 Findings) | Yes | SchemaGraphSQL: Efficient Schema Linking with Pathfinding Graph Algorithms for Text-to-SQL on Large-Scale Databases | AmirHossein Safdarian, Milad Mohammadi, Ehsan Jahanbakhsh Bashirloo, Mona Shahamat Naderi, Heshaam Faili | Findings of EACL 2026, pp. 2585-2599 | 2026 (arXiv v1 May 2025) | https://aclanthology.org/2026.findings-eacl.134 ; https://arxiv.org/abs/2505.18363 |
| NVIDIA Auto Ontology | Yes (GitHub repo, no paper) | NVIDIA/auto-ontology: "a Python framework for building semantic, graph-based reasoning layers over data" | NVIDIA (org repo) | GitHub, Apache-2.0 | 2026 | https://github.com/NVIDIA/auto-ontology |

Seed notes: both arXiv IDs supplied by the user are correct. SchemaGraphSQL's EACL version (read from the ACL Anthology PDF) adds Spider 2.0-Lite and an LLM-based FK-inference appendix (App. E) that are **not** in arXiv v1 (2505.18363v1 covers BIRD only). Auto Ontology is a software repository, not a paper: created 2026-04-27, last push 2026-12-09, 19,787 stars at the time of the GitHub API call, Apache-2.0.

## 2. Papers

### P1. DBAutoDoc (seed, closest)
- **Title:** DBAutoDoc: Automated Discovery and Documentation of Undocumented Database Schemas via Statistical Analysis and Iterative LLM Refinement
- **Authors:** Amith Nagarajan, Thomas Altman. **Venue/year:** arXiv preprint 2603.23050, Mar 2026 (no venue).
- **Link:** https://arxiv.org/abs/2603.23050. **Access:** full text (arXiv HTML; read up to roughly char 100k of 114k, which covers the body, Sec. 1-9 and App. A-B).
- **Problem:** "Dark databases" have no declared PKs, have FK constraints dropped for performance, use cryptic names, and have no ERD. Documenting them by hand costs an estimated $12k-48k for several hundred tables (Sec. 1.1).
- **Method:**
  - PK detection: name patterns plus uniqueness, scored as sPK = 50·f(u)+20n+15d+15p, threshold 70, with position heuristics H9-H12 (Sec. 4.2, App. A.1).
  - FK detection is a deterministic gated pipeline:
    - Target finding uses names and Levenshtein distance.
    - Tier-1 type prefilter, then Tier-2 pattern prefilter on 10 sampled values (cuts containment analysis by "60–80%").
    - Score sFK = 40·overlap + 20·name + 15·cardinality + 15·target-is-PK + 10·null. Overlap is the fraction of up to 500 sampled source values found in the target. A >20% orphan rate multiplies the score by 0.7. Threshold 60.
    - Gates G1-G8. G6 rejects candidates under 75% containment, "Calibrated to accommodate data quality issues while eliminating coincidental overlaps."
    - Fan-out penalty ψ(n) and adaptive weights (Sec. 4.3, App. A.2/A.4).
  - The LLM then makes forward and backward passes over the dependency graph ("backpropagation"-style propagation of corrections), with a convergence test of stability, confidence ≥0.6, and an LLM semantic-change check (Sec. 5).
- **Assumptions:**
  - Static schema; documentation is a batch job.
  - No declared keys needed.
  - Needs data access (1,000 sampled rows per table by default; sampling can be set to 0).
  - Needs an LLM (temperature 0.1).
  - Assumes English, Western-convention names ("Non-English column names reduce LLM effectiveness").
  - Benchmarks are SQL Server only; PostgreSQL and MySQL are "connectivity-tested" only.
- **Evaluation:**
  - Datasets: AdventureWorks2022 (71 tables), Chinook, Northwind, LousyDB (synthetic), OrgA and OrgB (private).
  - Metric: PK/FK P/R/F1 against stripped constraints, plus a weighted score S = 0.35·F1_FK + 0.30·F1_PK + 0.20·C_table + 0.15·C_col.
  - AdventureWorks FK: 90.0% P / 98.9% R / 94.2% F1; PK F1 95.0%; weighted score 96.1%.
  - Chinook 96.9%; Northwind 83.1%.
  - Ablation: "The deterministic gates account for a 23-point F1 improvement over LLM-only detection (71.7% to 94.2%)."
  - Cost: "approximately $0.70 per 100 tables" (abstract) vs "under $1.00 per 100 tables" (Sec. 7.6).
- **Internal inconsistencies (noted by me):**
  - The convergence cap is K_max=3 in Sec. 5.6 but defaults to 5 in Sec. 7.4.
  - The abstract says two model families; Table 4 shows three.
  - 71.7% appears for two different ablation rows.
- **Limitations / future work:**
  - Sec. 8.3: "LLM hallucination remains an irreducible risk"; "Statistical FK discovery is bounded by pattern recognizability"; quality degrades on empty or near-empty tables.
  - Sec. 8.4: contamination risk, limited DB diversity, a single evaluator, SQL Server-only.
  - Sec. 9: cross-platform validation, parallelization for "500+ tables", human evaluation (Cohen's κ), synthetic contamination-free benchmarks, a token cut of "an estimated 40–60%", and **"incremental/continuous analysis integrated with CI/CD pipelines"**.
- **Relevance to ARGUS:**
  - **Already does:** deterministic sampled containment plus naming plus cardinality FK inference on undocumented DBs, with an LLM for semantics. This is the most direct overlap with ARGUS's FK inferencer.
  - **Persistence:** state.json checkpoints and numbered run directories (Sec. 3.5-3.6, 6.4), but no hypothesis memory that a downstream agent consumes.
  - **Does not:**
    - Use any statistical correction for coincidental containment of small integer surrogate ranges. It relies only on a fixed 75% gate plus fan-out and PK-position heuristics, with no significance or expected-containment model.
    - Detect drift or re-run incrementally; it names this as future work.
    - Integrate with a Text-to-SQL agent or invalidate memory.
    - Run on PostgreSQL or SQLite (no evaluation there).

### P2. LLM-FK (seed)
- **Title:** LLM-FK: Multi-Agent LLM Reasoning for Foreign Key Detection in Large-Scale Complex Databases
- **Authors:** Zijian Tang, Ying Zhang, Sibo Cai, Ruoxuan Wang. **Venue/year:** arXiv 2603.07278, Mar 2026 (28 pp.; no venue).
- **Link:** https://arxiv.org/abs/2603.07278. **Access:** full text (HTML; body, tables and Limitations read; Appendix E.2 cost and the prompt appendices F/G were cut off).
- **Problem:** Missing FKs ("schema evolution, legacy migration, or intentional omission for performance"). Heuristics miss semantics; naive LLM use runs into search-space explosion, limited context and global inconsistency.
- **Method:** Four agents, all DeepSeek-R1 at temperature 0.
  - **Profiler:** single-column INDs via the SPIDER algorithm and MinUCCs via Metanome, both computed on data. The LLM picks one referenced unique key per table. Type pruning follows; declared PKs are not trusted.
  - **Interpreter:** writes a domain summary from table names, once per DB.
  - **Refiner:** multi-perspective CoT (syntactic, statistical, semantic) over serialized stats: coverage ratio, size ratio, out-of-range ratio, min/max, and the first 5 rows.
  - **Verifier:** global consistency. It keeps one target per source and breaks cycles by removing the weakest edge.
- **Assumptions:** Data access required; no declared keys needed; does not assume clean names (tested on anonymized and pinyin schemas); LLM required; static, batch, "once per database".
- **Evaluation:**
  - Datasets: TPC-H (8 tables, 9 FKs), Northwind (13/11), TPC-E (33/46), AdventureWorks (71/91), MusicBrainz (382/354; 2,458,624 column pairs).
  - Metric: P/R/F1 computed over the Profiler's candidate set.
  - LLM-FK F1: TPC-H 1.00, Northwind 1.00, TPC-E 0.93, AdventureWorks 0.94, MusicBrainz 0.95.
  - Baselines: MC-FK (Zhang et al. 2010), Fast-FK (Chen et al. 2014), HoPF (Jiang & Naumann 2020), ML-FK (Rostin et al. 2009), AutoSuggest (Yan & He 2020), Chorus (Kayali et al. 2023), End-to-End (Wu et al. 2025), Few-Shot, CoT. Best MusicBrainz baseline: HoPF 0.80.
  - Search space on MusicBrainz goes "from over 2.46×10^6 to only 2,306".
  - Missing-data (empty tables) test: F1 "remain above 90% across all datasets" (Sec. 4.5).
  - The backbone matters a lot (Table 9): LLaMA3.3 gets 0.70 on TPC-H; Qwen3-Max gets 0.78.
- **Limitations:**
  - The Limitations section mentions only "unexplored database domains with extremely large-scale or highly heterogeneous schemas".
  - Inferred by me: single-column INDs only; one main LLM; evaluation is restricted to the pruned candidate set, so recall lost in pruning is not counted.
  - The text claims pruning removes "exactly zero" true FKs, but Table 8 shows one wrong prune for LLaMA3.3 on AdventureWorks.
- **Relevance to ARGUS:**
  - **Overlap:** the profiling stage (IND + UCC) mirrors ARGUS's containment-based candidate generation.
  - **Does not:**
    - Model confidence or calibration; it outputs binary decisions.
    - Correct for small-range coincidental containment, beyond the LLM reasoning over "out-of-range ratio" and other stats.
    - Persist results or detect drift.
    - Re-detect incrementally.
    - Connect to Text-to-SQL.
  - Its multi-agent LLM cost is incurred again in full on every re-run.

### P3. SchemaGraphSQL (seed)
- **Title:** SchemaGraphSQL: Efficient Schema Linking with Pathfinding Graph Algorithms for Text-to-SQL on Large-Scale Databases
- **Authors:** AmirHossein Safdarian, Milad Mohammadi, Ehsan Jahanbakhsh (Bashirloo), Mona Shahamat Naderi, Heshaam Faili.
- **Venue/year:** Findings of EACL 2026, pp. 2585-2599. arXiv 2505.18363 (v1 May 2025).
- **Links:** https://aclanthology.org/2026.findings-eacl.134 ; https://arxiv.org/abs/2505.18363. **Access:** full text (EACL PDF via pdftotext, plus arXiv v1 HTML).
- **Problem:** Schema linking for large schemas, zero-shot and training-free.
- **Method:**
  - Build an undirected table graph from FKs.
  - One lightweight LLM call (Gemini 2.5 Flash) returns source and destination tables.
  - Take the union of all shortest paths between every source-destination pair ("force-union").
  - Where FKs are missing (Spider 2.0-Lite), App. E: "We infer likely foreign key relationships directly from raw SQL DDL statements using a single LLM call. The model examines table and column names". The candidates then pass "lightweight plausibility filters": type compatibility, *_id naming, and lexical similarity. **No data values are used.**
  - Prompt 6: "Infer relationships purely from table and column names".
  - arXiv v1 used only an "id"-name edge heuristic for sparse graphs.
- **Assumptions:** declared FKs, or names good enough for an LLM to guess FKs; static schema; no data access; LLM needed.
- **Evaluation:**
  - BIRD-Dev force-union: recall 95.71%, F6 95.43%, EMR 76.60%. EX with Gemini-2.5-Flash 62.91%, vs 51.50% baseline and 64.41% ideal linking.
  - Spider 2.0-Lite (FK-sparse) force-union: P 59.88 / R 47.37 / F6 47.64, vs LLM-as-linker P 89.93 / R 40.18 / F6 40.79.
  - Valid path in the inferred graph in "533 out of 547 cases (97.4%)".
  - BIRD MiniDev with Gemini-2.5-Pro: EX 64.46 vs 55.22.
- **Limitations (Limitation section):**
  - Not optimized for nested or compositional queries.
  - "on dense schema graphs with excessive or noisy foreign key links, shortest-path enumeration may yield overly broad candidate sets".
  - "we currently treat all join paths equally and do not apply weights or heuristics based on foreign key importance or estimated join cost".
  - Hosted APIs only.
  - Sec. 5 error analysis: 4.0% of missing tables were reachable only via longer paths, so "future work could explore semantic path weighting".
  - App. E admits: "if the graph were incomplete or noisy, linking performance would degrade."
- **Relevance to ARGUS:**
  - Shows the downstream value of an inferred join graph for Text-to-SQL.
  - Its FK inference is name-only LLM guessing with no data validation, no confidence on edges, no persistence and no reaction to schema change.
  - Spider 2.0-Lite recall (47%) shows how much FK-sparse settings hurt.
  - ARGUS's data-validated, confidence-carrying hypotheses could serve as edge weights, which is exactly the limitation they name.

### P4. NVIDIA Auto Ontology (seed; software, not a paper)
- **Title:** NVIDIA/auto-ontology, "a Python framework for building semantic, graph-based reasoning layers over data. It enables deterministic query generation, better context retrieval, and more explainable AI for LLM and agent workflows."
- **Authors:** NVIDIA (organization). **Year:** 2026 (repo created 2026-04-27, last push 2026-12-09). Apache-2.0.
- **Link:** https://github.com/NVIDIA/auto-ontology. **Access:** README and docs/architecture.md read in full via the GitHub API. No paper.
- **Problem:** Build a certified semantic layer (ontology) for Text-to-SQL agents over enterprise databases.
- **Method (docs/architecture.md):**
  - Catalog ingest reads tables, columns, keys, views and query history, and embeds into pgvector.
  - Per table: SQL profiling, then "LLM: foreign key candidates, junction tables" (`semantic/fk_suggester.py`).
  - Across tables: each FK column is linked to a term attribute, "declared key first; otherwise embedding search and an LLM pick, confirmed by comparing the two columns' distinct values, then a shortlist of keys whose values hold the column's. An inferred link is stored only if joining the two columns returns a row" (`semantic/semantic_fk.py`).
  - Experts certify elements. The ontology is stored in Postgres and exported as "Ossie YAML". Agent tools: `retrieve` (returns join paths via `find_join_path`) and `run_sql` (checks names against the catalog).
- **Assumptions:**
  - LLM-centric FK proposal; data validation is a weak existence check (the join returns at least one row), plus value-containment shortlisting.
  - Human certification expected.
- **Schema change handling:** "Catalog ingest runs ... at startup, every 24 hours, and whenever a connection is added." Semantic compilation also runs every 24 hours and on demand, and "Each compilation processes only tables that don't have a term yet, so terms you've edited are kept." So changes are found by periodic polling, and **existing tables whose structure changed are not re-processed**. There is no event-driven drift detection and no selective invalidation.
- **Evaluation:** The README claims the #1 position on the BIRD-Interact and BEAVER leaderboards; no numbers are given in the README. FK inference itself is not evaluated.
- **Relevance to ARGUS:** The closest *system*. It has persistent semantic memory, inferred and data-confirmed FKs, and join paths served to an agent. Gaps:
  - The "join returns ≥1 row" check is vulnerable to exactly the small-surrogate-range coincidental containment that ARGUS corrects for.
  - No confidence or hypothesis status on links beyond human certification.
  - Change handling is a 24 h poll, and it skips tables that already have a term.

### P5. Nexus
- **Title:** Nexus: Inferring Join Graphs from Metadata Alone via Iterative Low-Rank Matrix Completion
- **Authors:** Tianji Cong, Yuanyuan Tian, Andreas Mueller, Rathijit Sen, Yeye He, Fotis Psallidas, Shaleen Deep, H. V. Jagadish.
- **Venue/year:** arXiv 2602.08186, Feb 2026 (cs.DB; no venue listed).
- **Link:** https://arxiv.org/abs/2602.08186. **Access:** full text (HTML; body read, references truncated).
- **Problem:** Join graph inference (single-column PK/FK, 1:1, N:1) when data values are off-limits for privacy reasons. Uses metadata only: names, types and basic statistics (distinct count, nulls, min/max). States it assumes "no access to the actual data values within the columns."
- **Method:**
  - Empirical observation over 5,957 SchemaPile-Perm schemas: join adjacency matrices are sparse (~98% have density <0.02) and approximately low-rank (>95% have normalized rank <0.3) (Sec. 2.2).
  - Pruning by type, uniqueness, cardinality and domain subset (min/max).
  - Priors from XGBoost on name features, or from GPT-4o zero-shot with low/medium/high confidence mapped to 0.1/0.6/0.9.
  - Low-rank matrix completion: nuclear norm + L1, with query-log joins fixed to 1.
  - EM loop in which an LLM annotates column entity types and adjusts probabilities.
  - Nexus-Fast: a single iteration, no LLM.
- **Assumptions:** static schema; no data values; no declared keys needed; LLM optional (XGBoost variant); query logs optional.
- **Evaluation:**
  - Datasets: TPC-H, TPC-DS, BIRD-SQL dev (11 DBs, 75 tables, 324,415 candidates), REAL (production, 3 schemas; ground truth from query logs).
  - F1 (Table 3), Nexus-GPT-4o: TPC-H 0.88, TPC-DS 0.89, BIRD-SQL 0.83, REAL 0.61. GPT-4o alone: 0.78/0.81/0.56/0.49. Auto-BI: 0.56/0.52/0.32/0.08.
  - "more than 6x faster" fast mode (Sec. 4.4).
  - Baselines also include SemPy and, in the data-values setting, Aurum and DeepJoin.
- **Limitations (no dedicated section):**
  - Sec. 3.6: "the component of pruning join candidates is not perfect."
  - Focus on single-column joins; multi-column joins are about 3.5% of cases.
  - Sec. 4.2: "high false positive rates" on multi-source/production data for all methods.
  - LLM confidences are poorly calibrated, so they are mapped to fixed values.
- **Relevance to ARGUS:**
  - Carries probabilistic join scores, which comes closest to "confidence of inferred joins".
  - Deliberately avoids data access, so it cannot verify containment, while ARGUS is data-validated.
  - No schema evolution, no incremental update, no Text-to-SQL integration. The whole matrix is re-solved from scratch, although the low-rank formulation could in principle support warm-start updates (my observation, not theirs).

### P6. Scalable Join Inference for Large Context Graphs
- **Authors:** Shivani Tripathi, Ravi Shetye, Shi Qiao, Alekh Jindal. Affiliation is Tursio, inferred from the paper's references to "Tursio's" metric.
- **Venue/year:** arXiv 2603.04176, Mar 2026 (cs.DB; no venue).
- **Link:** https://arxiv.org/abs/2603.04176. **Access:** full text (HTML).
- **Problem:** Build join relationships for "context graphs" used by AI and QA over structured DBs. Wrong joins cause ambiguity and duplicated records.
- **Method:**
  - PK candidates: distinct ≥0.95 of row count and of the table's max distinct count; score from name similarity, distinct ratio and ID/key-name indicators.
  - IND detection: sample (default 10^6 tuples), remove NULLs, empties and outliers (keep the interquartile range). A pair passes only if all sampled FK values are in the PK column.
  - Score from five equal-weight features (distinct ratio, inverse dependency count, reference count, name sequence match, ID suffix); keep the best per table pair; threshold 0.4.
  - An LLM (unnamed) adjudicates IND candidates from names and sample values.
  - Query-history joins are parsed with ANTLR, validated by execution ("valid if it returns rows") and merged in.
  - Fact-to-dimension left-join trees use the product of IND scores.
  - User confirmations and rejections persist; inferred edges are shown dotted until confirmed.
- **Assumptions:** data access; LLM; static schema (schema change "not discussed"); single-column keys.
- **Evaluation:**
  - Join P/R/F1: TPC-H 78/78/78; TPC-DS 100/19/31; BIRD-Dev 96/71/81; Production (54 tables) 100/67/80; BEAVER 54/8/14.4.
  - IND counts initial → threshold → LLM: TPC-H 33→18→9; TPC-DS 327→97→19; Production 6185→2291→21.
  - PK on BIRD: accuracy 79%, P 88%, R 90%.
  - The abstract ("78–100%" precision) and Sec. 11 ("82–97%"; BEAVER "40%") are inconsistent.
- **Limitations:**
  - Sec. 5: "we may miss some valid inclusion dependencies if the samples are not representative enough."
  - Composite keys not detected (Sec. 10.1, 10.3).
  - Sec. 10.4: "current join score features and their weights need further analysis and tuning"; learned weights are future work.
  - Sec. 11: "extending the framework to multi-column and cross-database join discovery."
  - Query history "provides a way to evolve the inferred joins over time", but no mechanism is specified.
- **Relevance to ARGUS:** A very close architectural analogue: statistics, then LLM adjudication, then persisted user-confirmed joins. It lacks:
  - drift detection;
  - a small-range coincidence correction (it uses the interquartile range and the LLM only);
  - calibrated confidence;
  - targeted invalidation.
  Its low recall on TPC-DS and BEAVER suggests strict 100%-containment gating fails on real DW schemas.

### P7. Zhang et al. 2010: On Multi-Column Foreign Key Discovery (classic; directly anticipates the ARGUS small-range correction)
- **Authors:** Meihui Zhang, Marios Hadjieleftheriou, Beng Chin Ooi, Cecilia M. Procopiuc, Divesh Srivastava.
- **Venue/year:** PVLDB 3(1): 805-814, 2010. DOI 10.14778/1920841.1920942.
- **Link:** https://www.comp.nus.edu.sg/~vldb2010/proceedings/files/papers/R72.pdf. **Access:** full text (PDF via pdftotext; the text has some extraction noise).
- **Problem:** Single- and multi-column FK discovery when partial inclusion yields many false positives.
- **Key point for ARGUS:** Sec. 1 gives exactly the surrogate-key coincidence case: "Column Trade.TID contains all integers in the interval [1, 10000], while column Broker.BID, which is unrelated to TID, contains all integers in [1, 100]. A simple inclusion test would incorrectly report (Broker.BID, Trade.TID) ... This scenario arises frequently in practice because of autoincrement fields." It also notes that discarding prefix or suffix subsets "is not sufficient", because a random subset of a prefix still passes.
- **Method:**
  - Partial-inclusion prefilter: inclusion coefficient ≥ θ = 0.9, estimated with bottom-k sketches.
  - A **Randomness** rule: the hypothesis test that the FK's distinct values have the same distribution as the PK's. It uses Wilcoxon rank-sum for the single-column case and a grid/quantile-histogram Earth Mover's Distance for multi-column keys.
  - Two linear scans over the data.
  - Candidates are ranked by EMD, and a cut is placed at a "big jump" in EMD values.
- **Assumptions:** PK candidates are known or computed; data access; an ordered domain (numbers sorted numerically, strings lexicographically); no names used. Column names are mentioned as an orthogonal add-on that "can lead to false conclusions" (Sec. 5.x). Static data.
- **Evaluation:**
  - Datasets: TPC-H, TPC-E, Wikipedia (Mar 2008), IMDB (Jan 2010).
  - F-measure "above 0.8 at their respective sweet spot" for all three datasets in Fig. 7. "For IMDB, the answer set is exactly the golden standard."
  - Remaining TPC-H false positive: PartSupp.PS_AVAILQTY (1..9999) vs Supplier.S_SUPPKEY (1..10000), described as one "only a supervised algorithm would be able to recognize".
  - A Wikipedia FK with inclusion "only 51%" was missed under the 0.9 threshold.
- **Limitations:**
  - The cut-off (top-X%) is dataset dependent.
  - A distributional test cannot reject a dense, value-range-identical coincidence.
  - Real data violates ideal assumptions (Sec. 6).
- **Relevance to ARGUS:** **ARGUS's "correction for coincidental containment of small surrogate-key ranges" must be positioned against this paper.** The randomness/EMD test is the established answer to the same failure mode. ARGUS's novelty claim on that point should be limited to a different estimator, a sampling-aware form, integration with naming evidence, or calibration, not the idea itself.

### P8. Rostin et al. 2009: A Machine Learning Approach to Foreign Key Discovery
- **Authors:** Alexandra Rostin, Oliver Albrecht, Jana Bauckmann, Felix Naumann, Ulf Leser. **Venue:** WebDB 2009 (Providence, RI).
- **Link:** https://hpi.de/oldsite/fileadmin/user_upload/fachgebiete/naumann/publications/2009/WebDB09_crc.pdf. **Access:** full text.
- **Problem:** Inclusion dependencies (INDs) found by SPIDER include "many false positives due to spurious set inclusions". MSD (32 GB, 176 tables) has 40,415 INDs, "most of these INDs are spurious".
- **Method:** Ten SQL-computable features per IND, including coverage (F2), column-name similarity (F6) and out-of-range (F8). Classified with WEKA (NB, SVM, J48, DecisionTable).
- **Evaluation:**
  - Leave-one-database-out over UniProt, Movielens, TPC-H, Filmdienst and SCOP, with MSD held out.
  - "With the J48 algorithm, our approach consistently reaches F-measures above 80% and often close to 100%."
  - Worst result 0.71, best 1.0.
  - MSD held out: J48 F 0.78, rising to 0.99 when a small sample of MSD INDs is added to training.
  - F6 (ColumnName) and F8 (OutOfRange) are most discriminative.
- **Failure modes (Sec. 4.4):**
  - Empty tables.
  - Transitive and bidirectional FKs counted as false positives.
  - "Small tables" with low coverage and high OutOfRange.
- **Relevance to ARGUS:** Origin of the "containment + naming + range" feature family that ARGUS uses deterministically. Needs labeled training DBs. Static.

### P9. Koehler & Link 2025: Mining Meaningful Keys and Foreign Keys with High Precision and Recall
- **Authors:** Henning Koehler, Sebastian Link (DataViadotto Ltd). **Venue:** PVLDB 18(12): 5363-5366, 2025 (demo). DOI 10.14778/3750601.3750672.
- **Link:** https://www.vldb.org/pvldb/vol18/p5363-link.pdf. **Access:** full text (4-page demo; technical details are deferred to an unreviewed technical report).
- **Problem:** E/R profiling: separate meaningful UCs and INDs from ones that hold "accidentally on the repository".
- **Method:**
  - A hierarchy of key variants (possible / domain / partial / certain / candidate) for data with nulls.
  - Approximate mining via a "dirtiness" threshold.
  - An **orthogonality** measure: "accidental keys can be separated from meaningful keys because their data distributions on individual columns make it likely to form a key".
  - FK mining restricted to INDs that reference mined business keys.
  - Mod-2^i sampling.
- **Evaluation (demo scenarios):**
  - TPC-H: "100% recall and only few false positives ... in under ten seconds".
  - Hockey (22 tables): candidate keys go from 1,029 (orthogonality level 0, 6:55 min) to 37 (level 9, 2 s). FK mining over all 22 tables gives 101 candidates in 11:46 min, vs 56 in 2 s when restricted to identified business keys.
  - "The false positive candidate from customer to part table illustrates that results need to be carefully analyzed."
- **Assumptions:** human-in-the-loop validation ("Mining results are only recommendations"); static data; no LLM.
- **Relevance to ARGUS:** The newest classic-profiling work on accidental versus meaningful constraints. Its orthogonality targets accidental *keys*; the IND side relies on restricting to referenced business keys. It is an alternative to ARGUS's small-range correction and should be cited. No drift handling, no Text-to-SQL use.

### P10. Neurosymbolic Join Resolution for Enterprise Text-to-SQL
- **Authors:** Silvan Wiedmer, Albert Weichselbraun, Adrian M.P. Brașoveanu, Norman Süsstrunk.
- **Venue/year:** Posters, Demos, Blue Sky and Tutorials at SEMANTiCS 2026 (CEUR-WS Vol-4293, paper 60), Sep 2026.
- **Link:** https://ceur-ws.org/Vol-4293/paper60.pdf. **Access:** full text (short paper).
- **Problem:** "Production databases contain hundreds of tables, undocumented business logic and semantic relationships that no foreign-key constraint records", so LLMs build wrong joins.
- **Method:** A schema-level RDF knowledge graph with "explicitly modelled semantic joins", built "semi-automatically from database metadata, technical documentation, and manually curated join definitions". A deterministic Semantic Join Path Resolver returns the join; small on-premise LLMs (1.7B-31B) write the remaining clauses.
- **Evaluation:**
  - 216 questions enumerated from the KG's own join definitions (1-7 joins) on one production DB of nearly 300 tables. Metric: BIRD Soft F1.
  - Neurosymbolic mean Soft F1 vs neural: Qwen3-8B 0.997 vs 0.596; Gemma-4-31B 0.995 vs 0.770; Ministral-3-8B 0.946 vs 0.721.
  - Smaller models get worse: Llama 3.2-3B 0.065 vs 0.320.
- **Limitations (Sec. 3.3):** "The benchmark is enumerated from the same semantic join definitions the resolver consults, so it measures whether the model exploits correct join information rather than whether those definitions generalise ... validating the curated definitions themselves is a separate problem." Single DB.
- **Schema change:** the KG "remains stable under ordinary data updates and is regenerated only when the schema changes". This is full regeneration with no detection mechanism described.
- **Relevance to ARGUS:** Strong evidence that correct join knowledge matters most for enterprise Text-to-SQL. The joins are *curated by hand*, not inferred, and maintenance is wholesale regeneration. ARGUS addresses both the automatic inference and the selective invalidation.

### P11. In-depth Analysis of LLM-based Schema Linking
- **Authors:** George Katsogiannis-Meimarakis, Katsiaryna Mirylenka, Paolo Scotton, Francesco Fusco, Abdel Labbi.
- **Venue/year:** EDBT 2026 (Experiments & Analyses), OpenProceedings.
- **Link:** https://openproceedings.org/2026/conf/edbt/paper-24.pdf. **Access:** partial full text (method and ablation sections read via pdftotext; the result tables were not fully parsed).
- **Finding:** LLMs "often disregard the relational model that connects the DB elements. For this reason, junction tables that are needed to connect tables used in the query are often overlooked." Refinements tested:
  - FK-Path: predicted tables must be connected by FKs.
  - FK-Connection: add FK columns.
  - Ablation: "the `FK Connections` refinement technique has the largest impact among the techniques used."
- **Assumptions:** declared FKs (Spider, BIRD).
- **Relevance:** The most useful post-hoc fix depends on FK metadata. In undocumented DBs it depends on inferred FKs, which motivates ARGUS directly.

### P12. Auto-BI
- **Title:** Auto-BI: Automatically Build BI-Models Leveraging Local Join Prediction and Global Schema Graph.
- **Authors:** Yiming Lin, Yeye He, Surajit Chaudhuri. **Venue:** PVLDB 16(10): 2578-2590, 2023. arXiv 2306.12515.
- **Access:** abstract-only.
- **Summary:** Local join prediction plus a global k-MCA (arborescence) formulation. Evaluated on more than 100K real BI models and 4 TPC benchmarks, "over 0.9 F1-score".
- **Relevance:** Global structural consistency over local join scores, the same idea as LLM-FK's Verifier. Data access; static.

### P13. HoPF
- **Title:** Holistic primary key and foreign key detection.
- **Authors:** Lan Jiang, Felix Naumann. **Venue:** Journal of Intelligent Information Systems 54 (2020); online 2019. DOI 10.1007/s10844-019-00562-z.
- **Access:** abstract-only.
- **Summary:** Selects PKs and FKs jointly from UCCs and INDs, with prefilters and pruning. Retrieves "on average 88% of all primary keys, and 91% of all foreign keys".
- **Relevance:** The strongest classic baseline in LLM-FK (0.80 F1 on MusicBrainz).

### P14. Fast-FK
- **Title:** Fast Foreign-Key Detection in Microsoft SQL Server PowerPivot for Excel.
- **Authors:** Zhimin Chen, Vivek Narasayya, Surajit Chaudhuri. **Venue:** PVLDB 7(13): 1417-1428, 2014.
- **Access:** abstract-only.
- **Summary:** Fast FK detection shipped in PowerPivot.

### P15. SPIDER (IND discovery)
- **Title:** Efficiently Detecting Inclusion Dependencies.
- **Authors:** Jana Bauckmann, Ulf Leser, Felix Naumann, Véronique Tietz. **Venue:** ICDE 2007, 1448-1450 (poster).
- **Access:** abstract-only.
- **Summary:** Tests all attribute pairs in parallel in one sorted sweep. Unary, exact INDs.

### P16. MIND
- **Title:** Unary and n-ary inclusion dependency discovery in relational databases.
- **Authors:** Fabien De Marchi, Stéphane Lopes, Jean-Marc Petit. **Venue:** JIIS 32(1): 53-73, 2009.
- **Access:** abstract-only.
- **Summary:** Unary, then levelwise n-ary IND discovery; extensible to approximate INDs.

### P17. BINDER
- **Title:** Divide & Conquer-based Inclusion Dependency Discovery.
- **Authors:** Thorsten Papenbrock, Sebastian Kruse, Jorge-Arnulfo Quiané-Ruiz, Felix Naumann. **Venue:** PVLDB 8(7), 2015.
- **Access:** abstract and Sec. 1 read from the HPI PDF; authors verified on the title page.
- **Summary:** "up to 26x faster than Spider and more than 2500x faster than Mind".
- **Sec. 1 motivation:** "datasets produced by current applications are constantly changing ... so that metadata become quickly out-of-date". Despite this, the algorithm itself is a full static re-run.

### P18. FAIDA
- **Title:** Fast Approximate Discovery of Inclusion Dependencies.
- **Authors:** Sebastian Kruse, Thorsten Papenbrock, Christian Dullweber, Moritz Finke, Manuel Hegner, Martin Zabel, Christian Zöllner, Felix Naumann. **Venue:** BTW 2017, LNI P-265: 207-226.
- **Access:** abstract-only.
- **Summary:** Probabilistic and exact data structures. Guarantees all INDs are found, "only with a low probability false positives"; up to 6x faster.
- **Relevance (P15-P18):** Candidate generation for ARGUS. All are static, single-snapshot algorithms.

### P19. Incremental IND discovery
- **Title:** Incremental Discovery of Inclusion Dependencies.
- **Authors:** Nuhad Shaabani, Christoph Meinel. **Venue:** SSDBM 2017, 2:1-2:12. Journal follow-up: "Incrementally updating unary inclusion dependencies in dynamic data", Distributed and Parallel Databases (2018), DOI 10.1007/s10619-018-7233-5.
- **Access:** abstract-only.
- **Summary:** Maintains unary INDs under inserts and deletes via attribute clustering; runtime reduction "up to 99.9996%".
- **Relevance:** The only incremental IND work found. It handles **data** changes, not **schema** (DDL) changes, and does not connect to FK semantics or downstream consumers. A direct gap signal for ARGUS.

### P20. Data-lake join discovery: Aurum / JOSIE / DeepJoin / Starmie (abstract-only)
- **Aurum:** A Data Discovery System. Castro Fernandez, Abedjan, Koko, Yuan, Madden, Stonebraker, ICDE 2018. Builds an enterprise knowledge graph of column relationships with one-pass building and **sampling-based maintenance**. The maintenance part is a notable precedent for keeping discovered relationships fresh.
- **JOSIE:** Overlap Set Similarity Search for Finding Joinable Tables in Data Lakes. Erkang Zhu, Dong Deng, Fatemeh Nargesian, Renée J. Miller, SIGMOD 2019, 847-864. Exact top-k overlap search.
- **DeepJoin:** Joinable Table Discovery with Pre-trained Language Models. Yuyang Dong, Chuan Xiao, Takuma Nozawa, Masafumi Enomoto, Masafumi Oyamada, PVLDB 16(10), 2023 (arXiv 2212.07588). Embedding-based retrieval; reported average precision 72% (equi-join) and 91% (semantic join).
- **Starmie:** Semantics-aware Dataset Discovery from Data Lakes with Contextualized Column-based Representation Learning. Grace Fan, Jin Wang, Yuliang Li, Dan Zhang, Renée J. Miller, PVLDB 16(7): 1726-1739, 2023 (arXiv 2210.01922). This is *union* search, not join search; "+6.8 in MAP and recall".
- **Relevance:** These work at table-collection level, where joinability means value overlap, without PK/FK semantics. Overlap-based joinability is exactly what produces small-integer false positives.

### P21. CHORUS
- **Title:** CHORUS: Foundation Models for Unified Data Discovery and Exploration.
- **Authors:** Moe Kayali, Anton Lykov, Ilias Fountalis, Nikolaos Vasiloglou, Dan Olteanu, Dan Suciu. **Venue:** PVLDB 17, 2024 (arXiv 2306.09610).
- **Access:** abstract-only.
- **Summary:** An LLM handles table-class detection, column-type annotation and **join-column prediction**, beating task-specific models. Used as an LLM baseline in LLM-FK.

### P22. LLM schema documentation (abstract-only)
- **Wretblad et al.:** "Synthetic SQL Column Descriptions and Their Impact on Text-to-SQL Performance." Niklas Wretblad, Oskar Holmström, Erik Larsson, Axel Wiksäter, Oscar Söderlund, Hjalmar Öhman, Ture Pontén, Martin Forsberg, Martin Sörme, Fredrik Heintz. arXiv 2408.04691 (v4 Nov 2024). A gold column-description set on BIRD. Generated descriptions help, especially for large models; models "struggle with ambiguous columns".
- **Gao & Luo:** "Automatic database description generation for Text-to-SQL." Yingqi Gao, Zhiling Luo (Alibaba). arXiv 2502.20657, Feb 2025. Two-pass top-down and bottom-up description generation. On BIRD, "+0.93%" SQL accuracy vs no descriptions, "37% of human-level performance". Code: XiYan-DBDescGen.
- **Relevance:** Description generation assumes declared keys and is one-shot. Neither handles staleness after schema change.

### P23. Other 2026 items (abstract-only unless noted)
- **Executable Schema Contracts: From Automatic Ingestion to Multi-Source Retrieval.** Jonnalagedda, Yao, Gao, Hasson, Das. arXiv 2606.05415 (v2 Oct 2026). LLM schema discovery limited to observed fields; "Deterministic structural analysis infers identity keys, foreign keys, and source hierarchy". The schema "can optionally be extended through a monotonic protocol". Monotonic means append-only: no invalidation of earlier inferences. This is a gap signal.
- **Specification-Driven Data Architecture Reconstruction: From Physical Code to Logical and Conceptual Specifications.** Grynets, Pochernina, Lyashkevych. arXiv 2609.13929, Sep 2026.
  - A deterministic-first pipeline over Oracle DDL with no data access. Inferred PKs and FKs are kept in a separate review overlay.
  - LLM enrichment produced 100 FK candidates, "but only 17.9% of the logical-specification candidates and 17.5% of the conceptual-specification candidates had admissible parent tables".
  - Strong evidence that name-only LLM FK inference is unreliable, and that inferred FKs should stay "hypotheses", the same framing as ARGUS.
- **Discovering Relationships in Data Lakes Using Large Language Models: An Industrial Case (ColRel).** Diouan, Ferey, Loudcher, Darmont. DaWaK 2026, pp. 116-130; arXiv 2608.26750. Column embeddings from metadata and data, plus business-dictionary descriptions for coded ERP column names.
- **JoinGR: Learning to Traverse Join Graphs for Table Retrieval.** De, Chakraborty, Bandyopadhyay, Gupta. arXiv 2610.01064, Oct 2026. Traverses FK join graphs with a learned scorer; improves recall on BEAVER. It cites SchemaGraphSQL. Whether it handles missing FKs is not stated in the abstract.
- **DW-Bench: Benchmarking LLMs on Data Warehouse Graph Topology Reasoning.** Ahmed, Sakar. arXiv 2604.18964, Apr 2026. 1,046 questions on FK and lineage graph reasoning. It cites LLM-FK.
- **EviLink: Multi-Path Schema Linking with Uncertainty-Guided Evidence Acquisition for Large-Scale Text-to-SQL.** Zheng et al. (14 authors). arXiv 2605.29670 (v2 Sep 2026). Spider2-Snow field-level strict recall 93.04% at 116.55K tokens. It does not address FK inference.
- **"Identification of Relationships in Relational Databases Using Large Language Models".** FRUCT 2026, DOI 10.23919/FRUCT72713.2026.11787770. Listed by Semantic Scholar as citing LLM-FK. **UNVERIFIED: could not locate the paper itself.** Authors and content unknown.

## 3. Closest-to-ARGUS ranking (top 5)

1. **DBAutoDoc (P1).** Same target (undocumented DBs) and the same deterministic toolkit (sampled containment, naming, cardinality, gates), with LLMs layered on top. It persists run state but names "incremental/continuous analysis" as future work, and it has no small-range statistical correction beyond a fixed 75% gate.
2. **NVIDIA Auto Ontology (P4).** The closest *deployed system*: inferred FKs confirmed against data, persistent semantic memory consumed by a Text-to-SQL agent, and join paths served via tools. Its change handling is a 24 h poll that "processes only tables that don't have a term yet", and its FK validation is "the join returns a row".
3. **Scalable Join Inference for Large Context Graphs (P6).** Statistics, then LLM adjudication, then persisted user confirmations and rejections that feed downstream AI. Schema change is not discussed; query history "evolve[s] the inferred joins" without a specified mechanism.
4. **Zhang et al. 2010 (P7).** The canonical prior art for ARGUS's coincidental small-surrogate-range correction (the autoincrement [1,100] ⊂ [1,10000] example, solved by a randomness/EMD test). ARGUS must differentiate against it.
5. **LLM-FK (P2).** The strongest 2026 FK-detection accuracy (F1 ≥0.93 on 5 DBs incl. MusicBrainz), with an IND+UCC profiling front end like ARGUS's. Batch, binary decisions, no persistence or drift handling.

Honourable mentions:
- SchemaGraphSQL (P3) shows the downstream payoff of an inferred join graph, but uses name-only LLM edges.
- Nexus (P5) gives probabilistic join scores without data access.
- Koehler & Link (P9) separate accidental from meaningful constraints.

## 4. Gap signals (open problems relevant to ARGUS)

**G1. No FK/join-discovery system re-discovers incrementally after DDL change.**
- Every inference system reviewed is a batch run over a snapshot: P1, P2, P3, P5, P6 and Zhang 2010 (P7).
- DBAutoDoc lists "incremental/continuous analysis integrated with CI/CD pipelines" as future work (Sec. 9).
- Auto Ontology polls every 24 h and skips tables that already have a term.
- The Neurosymbolic resolver's KG "is regenerated only when the schema changes" (wholesale).
- Executable Schema Contracts extends its schema only through a "monotonic protocol", so there is no retraction.
- The only incremental IND work (Shaabani & Meinel 2017, P19) handles *data* inserts and deletes, not DDL, and has no link to downstream consumers.
- BINDER's own introduction says metadata "become quickly out-of-date", yet it offers only full re-runs.
- **Open problem:** event-driven, object-scoped re-verification of inferred FKs. This is exactly ARGUS's DDL-trigger / fingerprint plus targeted-invalidation design.

**G2. Re-discovery cost is reported but never amortized.**
- LLM-FK prunes 2.46×10^6 pairs to 2,306, but every run pays the full multi-agent LLM cost again.
- DBAutoDoc reports roughly $0.70-$1.00 per 100 tables per run.
- Nexus-EM's latency "depends on the number of iterations".
- No paper measures the cost of *keeping* discovered joins correct over a stream of schema changes. A natural ARGUS metric: re-verification work per DDL event vs full re-discovery.

**G3. Confidence on inferred joins is uncalibrated or absent.**
- LLM-FK, SchemaGraphSQL and Auto Ontology output binary edges.
- DBAutoDoc has a heuristic 0-100 score with fixed thresholds (60/70).
- Nexus maps LLM confidence to fixed 0.1/0.6/0.9 because LLMs give poorly calibrated confidence.
- Tursio (P6) shows unconfirmed edges as "dotted" but has no per-join confidence output, and says weights "need further analysis and tuning".
- SchemaGraphSQL explicitly lists unweighted join paths as a limitation; 4.0% of its misses lay on longer, unweighted paths.
- **Open:** calibrated, data-grounded join confidence that is carried into path selection and the agent's prompt.

**G4. Coincidental containment of small integer ranges is acknowledged but handled ad hoc in the LLM era.**
- Zhang 2010 (randomness/EMD) and Rostin 2009 (OutOfRange and coverage features; "small tables" listed as a failure mode) are the principled precedents.
- Koehler & Link 2025 use orthogonality, for keys.
- The 2026 LLM-era systems fall back to:
  - fixed containment gates (DBAutoDoc G6 at 75%);
  - "all sampled values contained" plus LLM adjudication (Tursio);
  - "join returns ≥1 row" (Auto Ontology; Tursio's query-history validation);
  - or no data at all (SchemaGraphSQL, Nexus, Spec-Driven Reconstruction).
- None of the LLM-era papers cites or reuses the randomness test.
- **Implication for ARGUS:** the correction is a defensible contribution only if framed against Zhang 2010, e.g. a sampling-aware expected-containment null model that combines with naming evidence. It should be evaluated on the autoincrement failure case specifically.

**G5. Name-only LLM FK inference is unreliable.**
- Spec-Driven Reconstruction: only 17.5-17.9% of LLM FK candidates had admissible parents.
- DBAutoDoc: LLM-only FK detection 71.7% F1 vs 94.2% with deterministic gates.
- SchemaGraphSQL on FK-sparse Spider 2.0-Lite reaches only 47.37% table recall.
- LLM-FK under an anonymized schema: MusicBrainz 0.38 to 0.76 depending on configuration.
- This supports ARGUS's choice of deterministic, data-validated inference.

**G6. Inferred relationships as revisable hypotheses with memory semantics.**
- Several 2026 works converge on treating inferred FKs as *hypotheses* separate from facts:
  - Spec-Driven Reconstruction: a separate "overlay ... keeps model hypotheses from being quietly treated as source-grounded facts".
  - Tursio: user confirm/reject.
  - Auto Ontology: expert certification.
  - Koehler & Link: "Mining results are only recommendations".
- None defines a lifecycle in which a hypothesis is invalidated or re-verified when the objects it touches change, or how the agent's stored memory (few-shot SQL, join paths, descriptions) is purged accordingly.
- MEM-SQL (arXiv 2611.18338, found via search snippet only, **not verified**) reportedly evaluates with static memory and notes that HARE does not handle drift. Area (b)/(c) reviewers should verify this.

**G7. Evaluation gaps.**
- FK discovery is evaluated on static benchmarks with stripped constraints (AdventureWorks, Northwind, TPC-*, MusicBrainz, BIRD).
- No benchmark measures FK/join inference *under schema evolution*.
- No benchmark measures end-to-end Text-to-SQL accuracy as a function of inferred-FK quality on undocumented DBs. SchemaGraphSQL's Spider 2.0-Lite experiment is the nearest.
- The Neurosymbolic paper notes its benchmark is circular: it is generated from the same curated joins the resolver uses.
- DBAutoDoc evaluates only on SQL Server. None evaluates on PostgreSQL or SQLite, ARGUS's targets.

## 5. BibTeX (verified works only)

```bibtex
@misc{nagarajan2026dbautodoc,
  title={DBAutoDoc: Automated Discovery and Documentation of Undocumented Database Schemas via Statistical Analysis and Iterative LLM Refinement},
  author={Nagarajan, Amith and Altman, Thomas},
  year={2026}, eprint={2603.23050}, archivePrefix={arXiv}, primaryClass={cs.DB}
}
@misc{tang2026llmfk,
  title={LLM-FK: Multi-Agent LLM Reasoning for Foreign Key Detection in Large-Scale Complex Databases},
  author={Tang, Zijian and Zhang, Ying and Cai, Sibo and Wang, Ruoxuan},
  year={2026}, eprint={2603.07278}, archivePrefix={arXiv}
}
@inproceedings{safdarian2026schemagraphsql,
  title={SchemaGraphSQL: Efficient Schema Linking with Pathfinding Graph Algorithms for Text-to-SQL on Large-Scale Databases},
  author={Safdarian, AmirHossein and Mohammadi, Milad and Jahanbakhsh, Ehsan and Shahamat Naderi, Mona and Faili, Heshaam},
  booktitle={Findings of the Association for Computational Linguistics: EACL 2026},
  pages={2585--2599}, year={2026},
  url={https://aclanthology.org/2026.findings-eacl.134}
}
@misc{nvidia2026autoontology,
  title={Auto Ontology},
  author={{NVIDIA}},
  year={2026}, howpublished={\url{https://github.com/NVIDIA/auto-ontology}},
  note={Software repository, Apache-2.0; accessed 2026-12-10}
}
@misc{cong2026nexus,
  title={Nexus: Inferring Join Graphs from Metadata Alone via Iterative Low-Rank Matrix Completion},
  author={Cong, Tianji and Tian, Yuanyuan and Mueller, Andreas and Sen, Rathijit and He, Yeye and Psallidas, Fotis and Deep, Shaleen and Jagadish, H. V.},
  year={2026}, eprint={2602.08186}, archivePrefix={arXiv}, primaryClass={cs.DB}
}
@misc{tripathi2026scalable,
  title={Scalable Join Inference for Large Context Graphs},
  author={Tripathi, Shivani and Shetye, Ravi and Qiao, Shi and Jindal, Alekh},
  year={2026}, eprint={2603.04176}, archivePrefix={arXiv}, primaryClass={cs.DB}
}
@article{zhang2010multicolumn,
  title={On Multi-Column Foreign Key Discovery},
  author={Zhang, Meihui and Hadjieleftheriou, Marios and Ooi, Beng Chin and Procopiuc, Cecilia M. and Srivastava, Divesh},
  journal={Proc. VLDB Endow.}, volume={3}, number={1}, pages={805--814}, year={2010},
  doi={10.14778/1920841.1920942}
}
@inproceedings{rostin2009ml,
  title={A Machine Learning Approach to Foreign Key Discovery},
  author={Rostin, Alexandra and Albrecht, Oliver and Bauckmann, Jana and Naumann, Felix and Leser, Ulf},
  booktitle={12th International Workshop on the Web and Databases (WebDB)}, year={2009}
}
@article{koehler2025meaningful,
  title={Mining Meaningful Keys and Foreign Keys with High Precision and Recall},
  author={Koehler, Henning and Link, Sebastian},
  journal={Proc. VLDB Endow.}, volume={18}, number={12}, pages={5363--5366}, year={2025},
  doi={10.14778/3750601.3750672}
}
@inproceedings{wiedmer2026neurosymbolic,
  title={Neurosymbolic Join Resolution for Enterprise Text-to-SQL},
  author={Wiedmer, Silvan and Weichselbraun, Albert and Bra{\c{s}}oveanu, Adrian M. P. and S{\"u}sstrunk, Norman},
  booktitle={Posters, Demos, Blue Sky, and Tutorials at SEMANTiCS 2026}, series={CEUR Workshop Proceedings}, volume={4293},
  year={2026}, url={https://ceur-ws.org/Vol-4293/paper60.pdf}
}
@inproceedings{katsogiannis2026schemalinking,
  title={In-depth Analysis of LLM-based Schema Linking},
  author={Katsogiannis-Meimarakis, George and Mirylenka, Katsiaryna and Scotton, Paolo and Fusco, Francesco and Labbi, Abdel},
  booktitle={Proceedings of the 29th International Conference on Extending Database Technology (EDBT)}, year={2026},
  url={https://openproceedings.org/2026/conf/edbt/paper-24.pdf}
}
@article{lin2023autobi,
  title={Auto-BI: Automatically Build BI-Models Leveraging Local Join Prediction and Global Schema Graph},
  author={Lin, Yiming and He, Yeye and Chaudhuri, Surajit},
  journal={Proc. VLDB Endow.}, volume={16}, number={10}, pages={2578--2590}, year={2023}
}
@article{jiang2020hopf,
  title={Holistic primary key and foreign key detection},
  author={Jiang, Lan and Naumann, Felix},
  journal={Journal of Intelligent Information Systems}, volume={54}, year={2020},
  doi={10.1007/s10844-019-00562-z}
}
@article{chen2014fastfk,
  title={Fast Foreign-Key Detection in Microsoft SQL Server PowerPivot for Excel},
  author={Chen, Zhimin and Narasayya, Vivek and Chaudhuri, Surajit},
  journal={Proc. VLDB Endow.}, volume={7}, number={13}, pages={1417--1428}, year={2014},
  doi={10.14778/2733004.2733014}
}
@inproceedings{bauckmann2007spider,
  title={Efficiently Detecting Inclusion Dependencies},
  author={Bauckmann, Jana and Leser, Ulf and Naumann, Felix and Tietz, V{\'e}ronique},
  booktitle={Proceedings of the 23rd International Conference on Data Engineering (ICDE)}, pages={1448--1450}, year={2007}
}
@article{demarchi2009mind,
  title={Unary and n-ary inclusion dependency discovery in relational databases},
  author={De Marchi, Fabien and Lopes, St{\'e}phane and Petit, Jean-Marc},
  journal={Journal of Intelligent Information Systems}, volume={32}, number={1}, pages={53--73}, year={2009},
  doi={10.1007/s10844-007-0048-x}
}
@article{papenbrock2015binder,
  title={Divide \& Conquer-based Inclusion Dependency Discovery},
  author={Papenbrock, Thorsten and Kruse, Sebastian and Quian{\'e}-Ruiz, Jorge-Arnulfo and Naumann, Felix},
  journal={Proc. VLDB Endow.}, volume={8}, number={7}, year={2015}
}
@inproceedings{kruse2017faida,
  title={Fast Approximate Discovery of Inclusion Dependencies},
  author={Kruse, Sebastian and Papenbrock, Thorsten and Dullweber, Christian and Finke, Moritz and Hegner, Manuel and Zabel, Martin and Z{\"o}llner, Christian and Naumann, Felix},
  booktitle={Datenbanksysteme f{\"u}r Business, Technologie und Web (BTW)}, series={LNI}, volume={P-265}, pages={207--226}, year={2017}
}
@inproceedings{shaabani2017incremental,
  title={Incremental Discovery of Inclusion Dependencies},
  author={Shaabani, Nuhad and Meinel, Christoph},
  booktitle={Proceedings of the 29th International Conference on Scientific and Statistical Database Management (SSDBM)}, pages={2:1--2:12}, year={2017},
  doi={10.1145/3085504.3085506}
}
@inproceedings{fernandez2018aurum,
  title={Aurum: A Data Discovery System},
  author={Castro Fernandez, Raul and Abedjan, Ziawasch and Koko, Famien and Yuan, Gina and Madden, Samuel and Stonebraker, Michael},
  booktitle={IEEE 34th International Conference on Data Engineering (ICDE)}, year={2018}
}
@inproceedings{zhu2019josie,
  title={JOSIE: Overlap Set Similarity Search for Finding Joinable Tables in Data Lakes},
  author={Zhu, Erkang and Deng, Dong and Nargesian, Fatemeh and Miller, Ren{\'e}e J.},
  booktitle={Proceedings of the 2019 International Conference on Management of Data (SIGMOD)}, pages={847--864}, year={2019}
}
@article{dong2023deepjoin,
  title={DeepJoin: Joinable Table Discovery with Pre-trained Language Models},
  author={Dong, Yuyang and Xiao, Chuan and Nozawa, Takuma and Enomoto, Masafumi and Oyamada, Masafumi},
  journal={Proc. VLDB Endow.}, volume={16}, number={10}, year={2023}
}
@article{fan2023starmie,
  title={Semantics-aware Dataset Discovery from Data Lakes with Contextualized Column-based Representation Learning},
  author={Fan, Grace and Wang, Jin and Li, Yuliang and Zhang, Dan and Miller, Ren{\'e}e J.},
  journal={Proc. VLDB Endow.}, volume={16}, number={7}, pages={1726--1739}, year={2023}
}
@article{kayali2024chorus,
  title={CHORUS: Foundation Models for Unified Data Discovery and Exploration},
  author={Kayali, Moe and Lykov, Anton and Fountalis, Ilias and Vasiloglou, Nikolaos and Olteanu, Dan and Suciu, Dan},
  journal={Proc. VLDB Endow.}, volume={17}, year={2024}
}
@misc{wretblad2024synthetic,
  title={Synthetic SQL Column Descriptions and Their Impact on Text-to-SQL Performance},
  author={Wretblad, Niklas and Holmstr{\"o}m, Oskar and Larsson, Erik and Wiks{\"a}ter, Axel and S{\"o}derlund, Oscar and {\"O}hman, Hjalmar and Pont{\'e}n, Ture and Forsberg, Martin and S{\"o}rme, Martin and Heintz, Fredrik},
  year={2024}, eprint={2408.04691}, archivePrefix={arXiv}
}
@misc{gao2025dbdesc,
  title={Automatic database description generation for Text-to-SQL},
  author={Gao, Yingqi and Luo, Zhiling},
  year={2025}, eprint={2502.20657}, archivePrefix={arXiv}
}
@misc{jonnalagedda2026contracts,
  title={Executable Schema Contracts: From Automatic Ingestion to Multi-Source Retrieval},
  author={Jonnalagedda, Padmaja and Yao, Yuguang and Gao, Xiang and Hasson, Hilaf and Das, Kamalika},
  year={2026}, eprint={2606.05415}, archivePrefix={arXiv}
}
@misc{grynets2026specdriven,
  title={Specification-Driven Data Architecture Reconstruction: From Physical Code to Logical and Conceptual Specifications},
  author={Grynets, Oleg and Pochernina, Olena and Lyashkevych, Vasyl},
  year={2026}, eprint={2609.13929}, archivePrefix={arXiv}
}
@inproceedings{diouan2026colrel,
  title={Discovering Relationships in Data Lakes Using Large Language Models: An Industrial Case},
  author={Diouan, Ahlame and Ferey, Eric and Loudcher, Sabine and Darmont, J{\'e}r{\^o}me},
  booktitle={28th International Conference on Big Data Analytics and Knowledge Discovery (DaWaK)}, pages={116--130}, year={2026},
  note={arXiv:2608.26750}
}
@misc{de2026joingr,
  title={JoinGR: Learning to Traverse Join Graphs for Table Retrieval},
  author={De, Sandipan and Chakraborty, Abhijit and Bandyopadhyay, Sambaran and Gupta, Vivek},
  year={2026}, eprint={2610.01064}, archivePrefix={arXiv}
}
@misc{ahmed2026dwbench,
  title={DW-Bench: Benchmarking LLMs on Data Warehouse Graph Topology Reasoning},
  author={Ahmed, Ahmed G. A. H. and Sakar, C. Okan},
  year={2026}, eprint={2604.18964}, archivePrefix={arXiv}
}
@misc{zheng2026evilink,
  title={EviLink: Multi-Path Schema Linking with Uncertainty-Guided Evidence Acquisition for Large-Scale Text-to-SQL},
  author={Zheng, Huawei and others},
  year={2026}, eprint={2605.29670}, archivePrefix={arXiv}
}
```

Notes:
- No BibTeX is given for the FRUCT 2026 paper (unverified), MEM-SQL (snippet only), or "The Case for Text-to-SQL Friendly Logical Database Design" (arXiv 2606.03145, abstract read but not reviewed as an entry; Zhang, Miao, Wang, Jun 2026).
- The HoPF volume and pages and the Aurum pages were not verified; those fields are omitted.

## 6. Queries

| # | Query | Where | What it turned up |
|---|---|---|---|
| 1 | arxiv.org/abs/2603.23050 | WebFetch (arXiv) | DBAutoDoc verified; ID correct |
| 2 | arxiv.org/abs/2603.07278 | WebFetch (arXiv) | LLM-FK verified; ID correct |
| 3 | SchemaGraphSQL EACL 2026 Findings | WebSearch | ACL Anthology 2026.findings-eacl.134; arXiv 2505.18363 |
| 4 | github.com/NVIDIA/auto-ontology | WebFetch + GitHub API (curl) | Repo verified (created 2026-04-27, Apache-2.0); README and docs/architecture.md read |
| 5 | arxiv.org/html/2603.23050 | WebFetch | DBAutoDoc full text |
| 6 | arxiv.org/html/2603.07278 | WebFetch | LLM-FK full text |
| 7 | arxiv.org/html/2505.18363 | WebFetch | SchemaGraphSQL v1 (BIRD only; no joinability step) |
| 8 | aclanthology.org/2026.findings-eacl.134.pdf | WebFetch + pdftotext | EACL version: Spider 2.0-Lite, App. E LLM FK inference, Limitation section |
| 9 | Zhang Hadjieleftheriou Ooi Srivastava "On multi-column foreign key discovery" PVLDB 2010 | WebSearch | Verified PVLDB 3(1); PDF links |
| 10 | Rostin Albrecht Bauckmann Naumann Leser "A machine learning approach to foreign key discovery" WebDB 2009 | WebSearch | Verified; HPI PDF |
| 11 | HoPF holistic primary key foreign key detection Jiang Naumann 2020 Knowledge and Information Systems | WebSearch | Venue is actually JIIS, not KAIS; also surfaced arXiv 2603.04176 |
| 12 | BINDER ... Papenbrock 2015; FAIDA Kruse 2017; MIND De Marchi | WebSearch | BINDER verified; FAIDA and MIND partial |
| 13 | LLM foreign key discovery undocumented database 2025 arXiv | WebSearch (extended) | Nexus 2602.08186, Exec. Schema Contracts 2606.05415, Spec-Driven Reconstruction 2609.13929, CoddLLM |
| 14 | text-to-SQL missing foreign keys join path inference schema linking 2025 2026 | WebSearch (extended) | EviLink 2605.29670, EDBT 2026 schema-linking analysis, X-SQL, vendor blogs |
| 15 | arxiv abs 2602.08186 / 2603.04176 / 2606.05415 / 2609.13929 / 2605.29670 | WebFetch (arXiv) | Abstracts verified for all five |
| 16 | arxiv.org/html/2602.08186 | WebFetch | Nexus full text |
| 17 | arxiv.org/html/2603.04176 | WebFetch | Tursio join inference full text |
| 18 | api.semanticscholar.org .../arXiv:{2603.23050, 2603.07278, 2505.18363, 2602.08186, 2603.04176}/citations | Semantic Scholar API | DBAutoDoc: the first call hit HTTP 429; the retry returned an empty citation list (0 forward citations indexed as of 2026-12-10). LLM-FK: FRUCT 2026 paper, DW-Bench. SchemaGraphSQL: BASIL-W, JoinGR, MDB-Link, Schema-First Retrieval, Neurosymbolic Join Resolution, surveys, SQL3M, KADP-SQL. Nexus: Tursio paper. Tursio: Context Flywheel (2611.40842) |
| 19 | "Neurosymbolic Join Resolution for Enterprise Text-to-SQL" | WebSearch + PDF (pdftotext) | CEUR Vol-4293 paper 60 (SEMANTiCS 2026); full text read |
| 20 | "Identification of Relationships in Relational Databases Using Large Language Models" FRUCT 2026 | WebSearch | Not found (UNVERIFIED). Surfaced ColRel 2608.26750 and "On the Limitations of LLMs for Conceptual Database Modeling" 2605.11986 |
| 21 | arxiv abs 2610.01064 (JoinGR), 2604.18964 (DW-Bench), 2608.26750 (ColRel) | WebFetch (arXiv) | Abstracts verified |
| 22 | LLM automatic column description generation database schema documentation text-to-SQL arXiv | WebSearch | Wretblad et al. 2408.04691; Gao & Luo 2502.20657 |
| 23 | Auto-BI Lin He Chaudhuri SIGMOD 2023 ... | WebSearch | Venue is actually PVLDB 16(10) 2023, not SIGMOD |
| 24 | Aurum ... ICDE 2018; JOSIE ... SIGMOD 2019 | WebSearch | Both verified; also WarpGate |
| 25 | Starmie ... PVLDB 2023; DeepJoin ... PVLDB 2023 | WebSearch | Both verified; also OmniMatch |
| 26 | Bauckmann ... SPIDER ICDE 2007; De Marchi ... JIIS 2009 | WebSearch | Both verified |
| 27 | Chen Chen Wang "Fast foreign-key detection in Microsoft SQL Server PowerPivot for Excel" PVLDB 2014 | WebSearch | Authors are actually Chen, Narasayya, Chaudhuri |
| 28 | Kayali Chorus ... PVLDB 2024 join discovery | WebSearch | CHORUS verified (arXiv 2306.09610) |
| 29 | "In-depth Analysis of LLM-based Schema Linking" EDBT 2026 authors | WebSearch, then openproceedings PDF + pdftotext | Search failed; PDF gave authors and FK-path findings |
| 30 | arxiv abs 2502.20657, 2408.04691 | WebFetch | Abstracts verified |
| 31 | spurious accidental inclusion dependencies integer surrogate keys foreign key discovery false positives | WebSearch | Rostin, HoPF, RED2Hunt 2503.20593, pointer to Koehler & Link 2025 |
| 32 | Koehler Link 2025 foreign key inclusion dependency discovery | WebSearch, then vldb.org PDF | PVLDB 18(12) demo; full text read |
| 33 | incremental foreign key inclusion dependency discovery dynamic data schema changes | WebSearch | Shaabani & Meinel SSDBM 2017, DAPD 2018; DynFD; EAIFD 2601.16025 |
| 34 | text-to-SQL agent persistent memory schema drift invalidation inferred joins 2026 | WebSearch (extended) | MEM-SQL 2611.18338 (snippet only), schema-grounded memory 2604.27906, blogs; no system combining all four |
| 35 | comp.nus.edu.sg/~ooibc/vldb10-pkfk.pdf, then the VLDB 2010 proceedings mirror R72.pdf | curl + pdftotext | First URL was not a PDF; mirror gave the full Zhang 2010 text |
| 36 | HPI WebDB09_crc.pdf | curl + pdftotext | Rostin 2009 full text |
| 37 | Shaabani Meinel "Incremental discovery of inclusion dependencies" SSDBM 2017; CIKM 2018 S-indd | WebSearch | SSDBM 2017 verified; CIKM 2018 not verified |
| 38 | Kruse ... "Fast approximate discovery of inclusion dependencies" BTW 2017 | WebSearch | FAIDA verified (LNI P-265: 207-226) |
| 39 | dblp search API for BINDER and SchemaPile | curl, WebFetch | Blocked (bot protection / non-JSON); BINDER authors then verified from the HPI PDF title page; SchemaPile not verified |
| 40 | foreign key discovery schema evolution re-discovery incremental LLM text-to-SQL undeclared relationships 2026 arXiv | WebSearch (extended) | "Same Data, Different Schemas" 2605.25838, "Text-to-SQL Friendly Logical Database Design" 2606.03145, EvoSchema 2603.10697 (pointer), RoboPhD 2601.01126; no incremental FK re-discovery work found |
| 41 | arxiv abs 2606.03145 | WebFetch | Abstract read; no FK-inference method described in the abstract |
| 42 | HPI 2015_papenbrock_divide.pdf | curl + pdftotext | BINDER authors and Sec. 1 "metadata become quickly out-of-date" quote |

Pointers not chased (for other areas): EvoSchema (arXiv 2603.10697; schema-evolution robustness, area c), MEM-SQL (2611.18338; memory, area b), SchemaPile (Döhmen et al. 2024; cited by Nexus, unverified here), WarpGate, OmniMatch, RED2Hunt (2503.20593).

