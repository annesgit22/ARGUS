# (e) Verification, self-correction, calibration, abstention, explanations for Text-to-SQL

Compiled 2026-12-10 for the ARGUS gap study. This was written under time pressure, and anything unfinished is marked **not checked**.

Access levels:
- **FULL**: I read the full text (arXiv HTML or PDF), searching the extracted text for method, results, limitations and joins.
- **PARTIAL**: I read the full text, but not every table was extracted.
- **ABS**: I read only the arXiv API metadata and abstract.
- **SNIPPET**: I saw only search-engine snippets.

The citation chase through Semantic Scholar **failed** with HTTP 429 rate limiting, even after retries. Instead, I found the newest relevant work with targeted 2026 searches (Q14–Q16). The forward-citation chase is **not checked**.

---

## 1. Seed verification

| Seed | Status | Verified reference |
|---|---|---|
| TrustSQL | **VERIFIED** (exists). Venue **UNVERIFIED**: arXiv still says "under review" (v6, 2 Jul 2024). I found no OpenReview or proceedings record (Q19). Do not cite it as ICLR. | Gyubok Lee, Woosog Chay, Seonhee Cho, Edward Choi (KAIST). "TrustSQL: Benchmarking Text-to-SQL Reliability with Penalty-Based Scoring." arXiv:2403.15879 (v1 23 Mar 2024, titled "TrustSQL: A Reliability Benchmark for Text-to-SQL Models with Diverse Unanswerable Questions"; v6 2 Jul 2024). Code: github.com/glee4810/TrustSQL |
| "Verifying Text-to-SQL Queries under Changing Business Semantics", arXiv 2610.41090 | **VERIFIED. The ID is valid.** | Genliang Zhu, Xiaobo Chen, Ziyuan Wang, Chu Wang. arXiv:2610.41090 [cs.AI], submitted 30 Oct 2026, 22 pp. No venue listed. |
| (side-check) "Somov & Tutubalina, SIGMOD 2025 adaptive abstention" | This is a **search-engine conflation, so the attribution is wrong**. The SIGMOD'25 paper "Reliable Text-to-SQL with Adaptive Abstention" is by Chen, Chen, Koudas and Yu (arXiv:2501.10858; PACMMOD 3(1), DOI 10.1145/3709719). Somov & Tutubalina wrote a different paper, "Confidence Estimation for Error Detection in Text-to-SQL Systems" (arXiv:2501.09527, AAAI 2025 per ojs.aaai.org listing, AAAI venue SNIPPET-level only). | — |

---

## 2. Papers

### A. Seeds and the closest works (FULL)

#### A1. TrustSQL: Benchmarking Text-to-SQL Reliability with Penalty-Based Scoring
- **Authors:** Lee, Chay, Cho, Choi (KAIST). arXiv:2403.15879v6 (2024). Venue unverified. https://arxiv.org/abs/2403.15879. Access: FULL (first 100k characters of the HTML).
- **Problem:** Users cannot tell which questions a model can answer, and models cannot abstain. The paper defines *reliability* as answering feasible questions with correct SQL and abstaining on infeasible ones.
- **Method:** The benchmark is built on ATIS, Advising, EHRSQL (single-DB) and Spider (cross-DB). Infeasible questions fall into these types:
  - schema-incompatible: column-surface, column-related, column-unrelated;
  - non-SQL;
  - external knowledge.

  Two families of approaches are compared:
  - **Pipeline:** an infeasibility classifier (CLS_M / CLS_P), then a generator (T5, SQLPrompt, DIN-SQL, MAC-SQL), then an SQL error detector (Error_M / Error_P).
  - **Unified:** uncertainty-based abstention (MaxEnt, MaxProb, FeatMD, FeatRMD) or prompting (SQLPrompt[Demo], [Voting]).
- **Metric RS(c) (Sec. 3.2, Eq. 1):**
  - +1 for correct SQL on a feasible question, or for abstaining on an infeasible one;
  - 0 for abstaining on a feasible question;
  - −c for wrong SQL on a feasible question, or for any SQL on an infeasible one.

  c takes the values 0, 10 and N.
- **Evaluation (Table 3, full data, ATIS / Advising / EHRSQL / Spider):**
  - Abstain-all baseline = 50.0.
  - c=0: best CLS_P→SQLPrompt = 88.9 / 88.7 / 85.3 / 67.1.
  - c=10: best CLS_P→SQLPrompt→Error_P = 51.4 / 45.8 / 46.7; on Spider, SQLPrompt[Voting] = 29.8.
  - c=N: every method is negative (e.g., −245.5 on ATIS; −2.1K on Spider).
- **Assumptions:** The schema is given as "Columns=[]+FK", i.e. declared FKs (App. D.1). Infeasibility is caused by *hypothetical columns*. The database is never altered.
- **Stated limitations (Sec. 7):**
  - the benchmark "does not encompass all those found in real-world scenarios";
  - it "focuses on single-turn text-to-SQL tasks";
  - API results "may not be reproducible";
  - future work: "developing agent-based methods that can plan ahead to achieve high performance in RS(N)".
- **Relevance to ARGUS:** This is the standard abstention metric, and ARGUS can adopt RS(c). However, infeasibility is defined only at the column/knowledge level. Joins are always declared, there is no notion of an *uncertain join*, and the schema never changes.

#### A2. Verifying Text-to-SQL Queries under Changing Business Semantics (seed)
- **Authors:** Zhu, Chen, Wang, Wang. arXiv:2610.41090 (Oct 2026). https://arxiv.org/abs/2610.41090. Access: FULL.
- **Problem:** "successful SQL execution does not establish semantic correctness under changing business definitions." The paper revalidates fixed queries after changes to refund attribution, tax treatment, eligible populations and FX dates.
- **Method:** An executable verification profile:
  - generates legal counterexample ledgers in an obligation- or coverage-guided order;
  - compares query output with a separately implemented evaluator using exact monetary arithmetic;
  - returns a verdict of Nonconforming (with a replayable witness), Not Refuted (finite scope only) or Inconclusive.
- **Evaluation (preregistered confirmation, 32 new families, 2 local models: gpt-oss-20b, gemma-4-12b):**
  - 192 cells: 144 nonconforming, 36 agreeing, 12 unresolved.
  - At 8 ledgers: guided checking detects 137/144, generic ordering 127/144, the current snapshot 81/144.
  - Guided minus generic = 6.9 points, 95% CI [2.1, 13.6], sign-flip p=0.0156.
  - 0/36 false rejections in every ledger arm.
  - Pilot: 104 of 144 cells were nonconforming, and the guided check detected 101.
  - LLM judges with the original prompt labeled nearly every query nonconforming (29/33 and 32/33 agreeing cells were wrongly rejected), so their "detection" reflects a near-constant verdict.
- **Assumptions:** An authored schema ("does not reproduce a client or company database", App. D). Relationships (payments/refunds → sales) are given. Joins are not inferred.
- **Stated limitations:**
  - "it does not test a change in database constraints or naturally migrated enterprise queries." (Sec. 3.4)
  - "Native constraint-aware tools, external schemas and changed legal domains were not part of this pilot." (Sec. 7.5)
  - "independent-schema transfer, business-legality and resource-aware choice ablations remain unexecuted." (App. A.4)
  - "A legal discrepancy refutes conformance; agreement remains restricted to the recorded suite." (abstract)
- **Relevance:** This is the closest *drift + verification + audit trail* work, but the drift is in **business semantics**, not **structural schema or join drift**. The paper explicitly leaves constraint and schema changes untested, which is ARGUS's territory. Its auditable witnesses parallel ARGUS's decision trace.

#### A3. Reliable Text-to-SQL with Adaptive Abstention (RTS)
- **Authors:** Kaiwen Chen, Yueting Chen, Nick Koudas, Xiaohui Yu. SIGMOD 2025 / PACMMOD 3(1), DOI 10.1145/3709719. arXiv:2501.10858. Access: FULL (first ~100k characters; the Conclusions section was not read).
- **Problem:** Schema linking is the most error-prone stage, and models output it confidently even when wrong.
- **Method:**
  - Branching-point predictors (per-layer MLPs on hidden states) with conformal prediction; mBPP aggregates by majority vote or random permutation, with guarantees 1−α/(1−θ) and 1−2α.
  - On a predicted branching point the system abstains, then either a surrogate filter (DeepSeek-7B) decides or a human confirms the table/column.
- **Evaluation (BIRD dev):**
  - Baseline schema-linking EM (table/col) 79.70 / 75.32.
  - mBPP-abstention EM 98.89 / 97.38, with FAR 12.77 / 13.53.
  - sBPP AUC 97.16 / 96.70.
  - Human-feedback EM 96.90 / 96.02.
  - EX: DeepSeek-7B+RTS 64.72 (golden schema 66.21); CodeS-15B+RTS 65.19 (golden schema 66.27).
  - User study: 10 beginners and 10 experts.
- **Assumptions:** Exchangeability. "Addressing performance consistency under data drift... is outside the scope of this paper." No FK or join-path modeling: abstention covers tables and columns only.
- **Stated limitations:**
  - Sec. 4.3, User Study: future work "may focus on user interaction via the development of a user-friendly HCI framework";
  - the human must be "familiar with the schema".
- **Relevance:** This is the strongest abstention-with-guarantees work. Its abstention unit is the *table/column link*, never the *join edge*. Drift is explicitly out of scope.

#### A4. Confidence Estimation for Error Detection in Text-to-SQL Systems
- **Authors:** Oleg Somov, Elena Tutubalina. arXiv:2501.09527 (Jan 2025); AAAI 2025 per ojs.aaai.org (SNIPPET). Access: FULL.
- **Problem:** Can uncertainty estimation detect erroneous generations under distribution shift?
- **Method:**
  - Selective classifier with a reject option (threshold, logistic regression, Gaussian mixture).
  - Max token entropy or normalized sequence probability as the score.
  - MinMax, Platt and isotonic calibration.
  - Models: T5-large/3B, DAIL-SQL (GPT-4), Llama3-8B.
  - Data: PAUQ XSP (cross-DB), Template SSP, TSL SSP, EHRSQL.
- **Evaluation:**
  - Average Brier score (MinMax / Platt / Iso): T5-3B 0.17 / 0.108 / 0.106; DAIL-SQL 0.239 / 0.16 / 0.152.
  - Error detection with GM: recall 0.798, FDR 0.364.
  - Best case, T5-3B on EHRSQL: recall 0.919, FDR 0.086.
- **Limitations:** "the generalizability of our findings may be limited" (Limitations). "Future research might concentrate on evaluation across a wider range of datasets and different aspects of compositionality" (Conclusion).
- **Relevance:** The paper shows that calibration degrades under cross-DB shift, a proxy for drift. It has no join or FK analysis and no in-place schema evolution.

#### A5. Text-to-SQL Calibration: No Need to Ask — Just Rescale Model Probabilities
- **Authors:** Ashwin Ramachandran, Sunita Sarawagi. arXiv:2411.16742 (2024); venue not checked. Access: FULL.
- **Method:** Full-sequence probability ("prod") with Platt or isotonic rescaling, compared with self-check and verbalized confidence. The setup covers 31 schemas from Spider and BIRD, with 5-fold schema-disjoint calibration.
- **Evaluation (Table 2, Llama-70B "prod"):**
  - Spider: BS-I 18.4, AUC 79.7, ECE-P 11.3.
  - BIRD: BS-I 19.1, AUC 74.7.
  - Self-check Bool (Llama-8B): Spider AUC 48.9.
  - Table 3, BIRD at threshold 0.9, schema-level vs schema-disjoint recall: 8.7 vs 2.8 (prod).
- **Key quote (Sec. 5):** "we observe significant variation in calibration across schema". Schema-level calibration (fitted on the same schema) beats schema-disjoint calibration.
- **Limitations (Sec. 7):** results "cannot guarantee these results will generalize to other models"; the study is restricted "to identifying the best calibration methods for generated SQLs ... similar to ... Spider and BIRD"; and "human evaluation is necessary after the models flag".
- **Relevance:** **Important for drift-aware confidence.** If calibration is schema-specific, a calibrator fit on yesterday's schema is stale after drift. Nobody studies recalibration when the schema changes.

#### A6. Confidence Estimation for Text-to-SQL in Large Language Models (SQL-Aware Confidence, SAC)
- **Authors:** Sepideh Entezari Maleki, Mohammadreza Pourreza, Davood Rafiei. arXiv:2508.14056 (2025). Access: PARTIAL.
- **Method:**
  - Black-box signals: consistency (execution- and embedding-based), verbalized confidence, self-check.
  - White-box: SQL-aware logit aggregation that prioritizes "Schema-Linking, JOIN conditions, and WHERE clauses" and drops formatting tokens.
- **Evaluation:** "SAC delivers up to a 12% improvement in AUC-ROC and reduces ECE by as much as 16% on BIRD relative to the best black-box competitor (p < 0.05)". The authors note that "BIRD's join-heavy queries expose many schema-linked tokens that SAC leverages."
- **Future work (Conclusions):** "evaluations on real-world databases".
- **Relevance:** This is the only calibration work that *weights JOIN tokens*. However, the weight is the model's token probability, not *external evidence that the join is valid*.

#### A7. What Predicts Correctness in Text-to-SQL? A Selective-Prediction Study
- **Author:** Robert Richardson. arXiv:2607.06799 (Jul 2026). Access: FULL.
- **Method:** Compares black-box UQ (string, structural and execution self-consistency, schema relevance, executability), log-probability, LLM judges and trained verifiers. Data: BIRD (800-question slice) and Spider multi-table.
- **Evaluation:**
  - Black-box signals: 0.61–0.68 AUROC (string self-consistency 0.675); log-probability 0.67.
  - LLM judges: 0.72 (GPT-4o-mini) to 0.78 (Claude).
  - Two-provider ensemble: 0.82 AUROC, ECE 0.03; it answers 27% of questions at 24% selective risk.
  - Fine-tuned verifiers: 0.77–0.79 in-distribution, ~0.66 on unseen schemas (leave-one-database-out).
  - Join count barely affects accuracy: 0/1/2/3+ joins give 0.48 / 0.45 / 0.41 / 0.45.
  - A single reflection round leaves self-reported confidence badly miscalibrated.
- **Limitations (Sec. 6):**
  - "two OpenAI generators and two judge providers";
  - "fine-tuned small and medium verifiers ... do not transfer reliably to unseen schemas";
  - "Our distribution-free certificates are conservative";
  - "Verifier-guided reranking, verifier-guided regeneration, and interactive clarification are natural next steps."
- **Relevance:** On benchmarks with *declared* FKs, joins are not where errors concentrate. A counterpoint and a motivating gap for ARGUS: no one has tested whether this holds when the FKs are *inferred*. Verifier transfer across schemas is also weak, which bears on drift.

#### A8. Trajectory-Derived Confidence for Reliable, Resource-Aware Clinical Text-to-SQL Agents (Sentinel)
- **Authors:** Mincheol Daniel Song, Joshua Ward, Jake Jung, Guang Cheng. arXiv:2610.04156; NeurIPS 2026 Workshop RAAAI. Access: FULL.
- **Method:**
  - Classifier confidence heads over the agent's transcript, plus engineered features.
  - Three stopping points: before the run, mid-run, and at delivery.
  - Chow's rule under EHRSQL's Reliability Score.
- **Features (App. I):** include **`bad_joins` = "count of equality join predicates whose column pair is not backed by a declared foreign-key relationship"**, along with failed_refs and ungrounded_frac.
- **Evaluation:**
  - At low stakes: RS rises from +0.08 to +0.24 (refuse-all = +0.03); delivered accuracy rises from 54% to 69% as coverage falls from 84% to 55%.
  - At high stakes: the unmonitored agent scores −3.02.
  - 13–28% of agent steps are eliminated.
  - `bad_joins` survives the incremental-AUROC screen for 2 of 5 agents (GPT-4o, Llama-3.1-8B; Table 6). The execution feature family carries most of the weight.
- **Limitations:**
  - "The evaluation is limited to a single benchmark and database";
  - unanswerable questions "come from a small set of short templates";
  - "a monitor frozen at deployment faces an agent whose behavior may drift";
  - future work: "a monitor that transfers across schemas is far more useful than one that needs to be rebuilt per database."
- **Relevance:** **Closest existing join-evidence-aware abstention signal.** Its join evidence is binary (declared FK or not) and is treated as a *penalty*. In an undocumented DB every join would be "bad", so the feature cannot distinguish strong from weak inferred joins.

#### A9. TraceSQL: Traceable Answerability Estimation for Reference-Free Text-to-SQL Verification
- **Authors:** Shukla, Panda, Bhaduri, Banerjee, Rangarajan, Krishnamurthy. arXiv:2608.17795 (Aug 2026). Access: PARTIAL.
- **Method:**
  - 67 diagnostic features (ambiguity, question planning, 32 Pair-Analyzer rules, SQL-AST structure, intent alignment), each linked to retained evidence.
  - Pair-Analyzer join features include "Join_Relationship_Support: Whether the join relationship is explicitly supported by catalog metadata", "Join_Key_Support: Whether the join keys are explicitly documented as relationship keys", and join data-type compatibility.
  - Extra-Trees model with SHAP and permutation importance.
- **Evaluation (11 held-out BIRD dev DBs):** 66.47% F1 and 64.48% ROC-AUC, versus GradeSQL-7B ORM at 61.87% F1 and 58.26% ROC-AUC. Join features were not among the reported top drivers (the main text names SQL-structure and grounding features; the full SHAP table is not checked).
- **Future work (Sec. 10):** scale training from 2,000 to 5,284 candidates, and achieve tighter integration with ORMs.
- **Relevance:** The closest *traceable verifier* to ARGUS's decision trace. Join support is again **binary and catalog-based** (documented or not), with no graded evidence strength.

#### A10. EvoSchema: Towards Text-to-SQL Robustness against Schema Evolution
- **Authors:** Tianshu Zhang, Kun Qian, Siddhartha Sahai, Yuan Tian, Shaddy Garg, Huan Sun, Yunyao Li. PVLDB 18 (vldb.org/pvldb/vol18/p3655-zhang.pdf); arXiv:2603.10697. Access: FULL.
- **Method:**
  - Ten perturbations on BIRD: add, remove, rename, split and merge, at both column and table level.
  - FKs are updated along with renamed or removed tables.
  - Training with augmented perturbations.
  - Out-of-scope cases (removing gold columns or tables) where the model should abstain.
- **Evaluation:**
  - Perturbation training gives up to +33 table-match F1 / +19 EX on add-tables, and +14 / +12 on split-tables.
  - Sec. 6.4: out-of-scope training makes the model "more conservative ... sometimes abstaining even when the gold SQL is valid", and "the TP is only around 84%, which indicates that the model still has a 16% chance to make a prediction even when there should not be an SQL".
  - Sec. 6.5: untrained models "predict SQL queries that join all available tables".
- **Limitations:** No explicit limitations section was found in the HTML (not checked in the PDF).
- **Relevance:** Drift-induced abstention, learned by fine-tuning. It has no confidence scores, no drift *detection*, and FKs are always declared and kept consistent by construction.

#### A11. PRACTIQ: A Practical Conversational Text-to-SQL Dataset with Ambiguous and Unanswerable Queries
- **Authors:** Dong et al. (12 authors, AWS). arXiv:2410.11076 (v2). Venue not checked. Access: FULL.
- **Method:** Four ambiguous and four unanswerable categories, built on Spider dev; ~2,800 conversations of 4 turns each. The categories include **"Unsupported Join: Questions that ask information covering tables in the database that cannot be joined (are not connected by foreign keys)"**, with 213 examples.
- **Evaluation:**
  - 9-way classification: Claude 3.5 Sonnet 77.4% (74.3% without oracle cell values).
  - DIN-SQL clarification SQL: best average on ambiguous/unanswerable questions 72.15% (Claude 3.5 Sonnet) and 71.95% (Mixtral-large-v2).
- **Limitations:** "we were unable to generate additional data to fine-tune open-source LLMs."
- **Relevance:** **Direct gap evidence.** "Unanswerable" is *defined* as "no declared FK". In an undocumented DB this label is wrong whenever an undeclared join exists. ARGUS's inferred FKs with confidence would turn these cases into "answerable with stated join uncertainty".

#### A12. Understanding the Effect of Algorithm Transparency of Model Explanations in Text-to-SQL Semantic Parsing
- **Authors:** Daking Rai, Rydia R. Weiland, Kayla M. G. Herrera, Tyler H. Shaw, Ziyu Yao. arXiv:2410.16283v2 (2024); venue not stated. Access: FULL (first 100k characters).
- **Method:** 97 valid non-programmer participants, between-subjects, in three conditions:
  - Low: confidence only;
  - Medium: confidence plus LERG-S attribution;
  - High: confidence plus step-by-step NL explanation with per-step confidence.

  Parser: T5-base (57.9% EX). 30 tasks (17 correct, 13 incorrect).
- **Evaluation (Table 1):** accuracy at judging correct / incorrect predictions:

  | Condition | Correct preds | Incorrect preds |
  |---|---|---|
  | Overall | 70.16% | 47.66% |
  | Low | 68.82% | 49.48% |
  | Medium | 68.56% | 48.55% |
  | High | 72.77% | 45.27% |

  Participants saw the model as "99.99% certain" while wrong. No p-values are given for condition differences.
- **Limitations / future work (Sec. 9):** "Counterfactual questions as explanations", "Dynamic explanation types that calibrate human-AI trust".
- **Relevance:** **Explanations did not measurably help users catch wrong SQL.** Users caught under half of the wrong predictions in every condition. Raw token confidence was uninformative. The study has no joins.

#### A13. SQLucid: Grounding Natural Language Database Queries with Interactive Explanations
- **Authors:** Yuan Tian, Jonathan K. Kummerfeld, Toby Jia-Jun Li, Tianyi Zhang. UIST '24, DOI 10.1145/3654777.3676368; arXiv:2409.06178. Access: FULL (first 100k characters).
- **Method:** Step-by-step NL explanations, visual correspondence, intermediate results and editable steps, built on SmBoP.
- **Evaluation:**
  - Study 1 (N=30, within-subjects): task accuracy MISP 56%, DIY 67%, SQLucid 85% (ANOVA p=7.99e-25); self-reported confidence 6.42 vs 5.29 vs 3.79 (out of 7).
  - Study 2 ablation (N=8): 81.6–84.3%.
  - Expert upper bound on 100 Spider tasks: 89%.
- **Limitations (Sec. 9.5):**
  - participants were "all university students";
  - future work suggests showing "model confidence scores";
  - JOINs were hard: participants "struggled to understand complex operations like JOINs" (Sec. 4.1).
  - The study measures *task completion and repair*, not detection of silently wrong SQL. It has no join-specific error analysis.
- **Relevance:** The strongest positive explanation result, and it explicitly calls for confidence display. Joins are flagged as the hardest thing to explain.

#### A14. Natural Language Interfaces for Databases: What Changes for SQL-Literate Users?
- **Authors:** Panos Ipeirotis, Haotian Zheng. arXiv:2511.14718v4 (2025). Access: FULL.
- **Method:** Between-subjects study, N=20 (10 per arm), comparing a GPT-4o NLIDB with Snowflake on 12 BIRD tasks.
- **Evaluation:** 31% faster per query. Accuracy 46% vs 64% (p=0.08; the gap is 14 points without one timed-out session). Positive remarks during a task did not predict correctness.
- **Limitations (Sec. 5.3):**
  - power covers only medium-to-large effects;
  - "Enterprise databases with hundreds of tables, complex joins ... may present challenges these tasks did not surface."
- **Future work (Sec. 6):** "when the model produces a quietly wrong query, do users catch it?"
- **Relevance:** The newest human-centered evidence. The verification burden moves to the user, and catching silently wrong SQL remains an *open* question.

#### A15. Bounded Semantic Planning and Deterministic Compilation for Reliable Enterprise Text-to-SQL (SPC)
- **Author:** Yi Ai. arXiv:2608.16663 (Aug 2026), DOI 10.5281/zenodo.21966805. Access: FULL (PDF).
- **Problem:** In enterprise schemas, "SQL can execute successfully while using the wrong relationship role or aggregation grain."
- **Method:** The LLM only chooses among *governed* routes. A semantic graph, authored as an ontology plus a physical mapping with join predicates, roles and cardinalities, drives deterministic compilation, deterministic checks, and refusal.
- **Evaluation (ACME insurance, 38 questions × 3 runs):**
  - SPC correct on every run for 37 questions (97.4%), versus 21 (55.3%) for direct generation; McNemar p=3.05e-5.
  - 1 refusal and 0 wrong-but-executed runs out of 114, versus 29 wrong runs for the baseline.
- **Threats to validity (Sec. 9):** "Single domain"; "Researcher involvement"; "Development on the benchmark". Sec. 6.6: the gain "comes with substantial authored structure and implementation cost."
- **Relevance:** Shows that *wrong join paths* are a major enterprise failure, and that refusal is safe when join knowledge is *curated*. ARGUS targets the case where that semantic graph does not exist and must be inferred with confidence.

### B. Abstract-level or partial works (labelled)

| Work | Ref | Access | One-line content and relevance |
|---|---|---|---|
| DIN-SQL | Pourreza & Rafiei, NeurIPS 2023, arXiv:2304.11015 | ABS | Decomposition plus self-correction; 85.3 EX on Spider test, 55.9 on BIRD test. Self-correction is execution/LLM-based, with no confidence or abstention. |
| MAC-SQL | Wang et al., COLING 2025, arXiv:2312.11242 | ABS | Decomposer, selector and refiner agents; 59.59 EX on BIRD test with GPT-4. The refiner fixes execution errors only. |
| CHESS | Talaei et al., arXiv:2405.16755 | ABS | IR, schema selector, candidate generator and unit tester; 71.10 on BIRD test. EvoSchema found CHESS over-prunes under merge perturbations. |
| CHASE-SQL | Pourreza et al., arXiv:2410.01943 | ABS | Multi-path candidates plus a fine-tuned pairwise selector; 73.0 on BIRD test. Selection, not abstention. |
| MAGIC | Askari, Poelitz, Tang, AAAI 2025, arXiv:2406.12692 | ABS | Multi-agent auto-generated self-correction guidelines that outperform human-written ones. |
| ReFoRCE | Deng et al., arXiv:2502.00675v5 | ABS | Self-refinement plus majority-vote consensus that *defers* low-agreement cases, then column exploration; 35.83 on Spider 2.0-Snow, 36.56 on Spider 2.0-Lite (v1 numbers differ: 26.69 / 24.50, per SNIPPET). |
| Reward-SQL | Zhang et al., arXiv:2505.04671v3 | ABS (+SNIPPET: 68.9% BIRD dev, Qwen2.5-Coder-7B) | Process reward model over Chain-of-CTEs. |
| Calibrating LLMs for Text-to-SQL via Sub-clause Frequencies | Liu, Wang, Preoţiuc-Pietro, Chandarana, Gupta, EMNLP 2025, arXiv:2505.23804 | PARTIAL (headline numbers not extracted) | Platt scaling plus multivariate Platt over per-clause frequency scores. Limitations: English only, multi-sample cost, zero-shot Llama only. |
| AMBROSIA | Saparina & Lapata, NeurIPS 2024 D&B, arXiv:2406.19073 | ABS | Scope, attachment and vagueness ambiguity; LLMs struggle. |
| AmbiSQL | Ding et al. (Alibaba), SIGMOD'26 demo, arXiv:2508.15276 | ABS (+SNIPPET: 87.2% ambiguity-detection precision) | Interactive multiple-choice disambiguation. |
| Interactive Text-to-SQL via Expected Information Gain | Qiu et al., arXiv:2507.06467 | ABS | Keeps a distribution over SQL candidates and asks the most informative clarification. |
| PleaSQLarify | Chan, Sevastjanova, El-Assady, CHI'26, arXiv:2603.01795 | ABS | Visual pragmatic repair; 12-participant study. |
| BIRD-INTERACT | Huo et al., ICLR 2026 Oral, arXiv:2510.05318 | ABS | Multi-turn benchmark with user simulator and ambiguity/error recovery. |
| LatentRefusal | Ren et al., arXiv:2601.10398 | ABS | Hidden-state probe for answerability; avg F1 88.5% across 4 benchmarks; ~2 ms overhead. |
| PremiseSQL | Lin et al., arXiv:2610.22158 | PARTIAL | 1,800 flawed and 1,800 original queries. Its taxonomy includes E2.2 "Required schema elements or relations are absent or incompatible" and E3.2 "Required tables, columns, or relations are not provided". Critique prompting causes false invalid judgments on originals. |
| Query Carefully | Saxer et al., HC@AIxIA+HYDRA 2025, arXiv:2512.21345 | ABS | OncoMX-NAQ with 80 no-answer questions; detection accuracy 0.8; missing-value 0.5, column ambiguity 0.3. |
| Certified Against Which Oracle? | Liu, Qiao, Zhang, Chen, arXiv:2609.25938 | ABS | Conformal abstention risk depends on the label oracle: +2.73 to +10.23 points of held-out risk; at nominal 0.10, experts see 20.0 / 17.2 points of risk. |
| SpotIt | Klopfenstein et al., ICLR 2026, arXiv:2510.26840 | ABS | Bounded equivalence verification shows that test-based EX overlooks differences. |
| ScenarioBench | Atf & Lewis, LMD Workshop 2025, arXiv:2509.24212 | ABS | Trace-grounded compliance evaluation with explanation-hallucination rate. |
| DIY | Narechania, Fourney, Ramos, Lee, IUI 2021, DOI 10.1145/3397481.3450667 | SNIPPET | Debug-it-yourself with incremental subqueries; 12-user exploratory study. |
| STEPS | Tian et al., EMNLP 2023, arXiv:2305.07372 | ABS | Editable step-by-step explanations; 24-participant study beat DIY and MISP. |
| Ning et al. | IUI 2023 ("An Empirical Study of Model Errors and User Error Discovery and Repair Strategies...") and TiiS 2024 extension, arXiv:2402.07304 | ABS + SNIPPET | 26-participant study: DIY, SQLVis and conversational mechanisms had "limited impact" on error discovery and repair. |
| EviLink | Zheng et al., arXiv:2605.29670 | ABS | Uncertainty-aware multi-path schema linking; 93.04% field-level recall on Spider2-Snow. |
| DexterSQL | arXiv:2608.11889 | ABS (+SNIPPET: join checks via coverage/fanout, skipped without a PK/FK path) | BIRD dev 70.4 (GPT-OSS-120B), 72.9 (GPT-5.2). |
| Same Data, Different Schemas | Kanchinadam, Menachery, Deshpande, aiDM'26, arXiv:2605.25838 | ABS | Equivalent schemas yield different answers. |
| CORE-T | Soliman et al., EMNLP 2026, arXiv:2601.13111 | ABS | Joinability cache for table retrieval without gold FKs. |
| Reimagining Text-to-SQL survey | arXiv:2611.00171 | SNIPPET only (not checked) | Names auditability and provenance as a responsible-AI dimension. |

---

## 3. Closest to ARGUS (top 5)

1. **Sentinel (2610.04156).** Abstention that already uses a join-evidence feature (`bad_joins`, measured against *declared* FKs) and warns about drift. It is binary, declared-only, and evaluated on a single DB.
2. **Verifying ... Changing Business Semantics (2610.41090).** Drift, verification and auditable witnesses. It covers semantic drift only and explicitly does not test constraint or schema change.
3. **TraceSQL (2608.17795).** A traceable verifier with catalog-based join-support features. It is binary, documented-only, with no drift.
4. **PRACTIQ (2410.11076) together with TrustSQL (2403.15879).** The abstention benchmarks. PRACTIQ's "Unsupported Join" equates "no declared FK" with unanswerable; TrustSQL's RS(c) is the metric ARGUS should report.
5. **RTS (2501.10858).** Conformal abstention on schema links with human-in-the-loop. Its unit is tables and columns, not join edges, and drift is out of scope.

Honorable mentions: SPC (2608.16663), for curated join governance and refusal; Ramachandran & Sarawagi (2411.16742), for schema-specific calibration.

---

## 4. Gap signals

**G1. Join-evidence-aware abstention.**
- Where it exists, join evidence is **binary and tied to declared or catalog metadata**: Sentinel `bad_joins`, TraceSQL Join_Relationship_Support / Join_Key_Support, PRACTIQ "Unsupported Join", DexterSQL skipping checks without a PK/FK path.
- I found no work that feeds a **graded confidence for an inferred join** (inclusion coefficient, coincidence correction, naming) into answer-level confidence or abstention. Searches Q12 and Q20 turned up nothing (the "97–100% containment" preprint in Q20 was SNIPPET-only and not checked).
- In an undocumented DB, every Sentinel join is "bad" and every PRACTIQ cross-table question is "unanswerable", so these signals collapse.
- Counter-evidence to address: on BIRD with declared FKs, join count barely changes accuracy (2607.06799, Table 7). ARGUS should test whether this still holds once FKs are hidden.

**G2. Drift-aware confidence.**
- Calibration varies "significantly ... across schema" (2411.16742).
- Trained verifiers drop from 0.77–0.79 to ~0.66 AUROC on unseen schemas (2607.06799).
- RTS puts data drift out of scope.
- Sentinel notes that a frozen monitor faces drift and must be rebuilt per DB.
- EvoSchema tests robustness and abstention under schema change, but produces no confidence and does no drift detection.
- The seed paper handles *semantic* drift only and leaves "a change in database constraints" untested.
- **Nobody recalibrates or downgrades confidence when the schema or join hypotheses change.** This is an open space for ARGUS (hypothesis memory, drift detector, confidence decay).

**G3. Explanations that measurably help users catch wrong SQL.**
- Evidence is mixed to negative:
  - Rai et al.: under 50% of wrong predictions caught in every condition; confidence displays were often "99.99%" while wrong.
  - Ning et al.: "limited impact".
  - Ipeirotis & Zheng: catching quietly wrong queries is still an open question.
  - SQLucid is the main positive result (85% task accuracy), but it measures repair success with students and no join-specific analysis, and it explicitly asks for confidence display as future work.
- **No study tests whether showing *join provenance and evidence strength* helps users catch wrong joins.** SQLucid reports that participants struggled most with JOINs.

**G4. Decision traces and auditability.** TraceSQL, ScenarioBench and the seed paper's replayable witnesses each provide traces. None links a trace to *schema hypotheses*, i.e. which joins were inferred, with what evidence, and when they were last validated.

**G5. Evaluation-label caveat for any ARGUS abstention claim.** Abstention risk depends on the oracle used for labels (2609.25938), and EX overlooks differences between queries (SpotIt). ARGUS should report risk–coverage under stricter labels.

---

## 5. BibTeX (verified works only)

```bibtex
@misc{lee2024trustsql,
  title={TrustSQL: Benchmarking Text-to-SQL Reliability with Penalty-Based Scoring},
  author={Lee, Gyubok and Chay, Woosog and Cho, Seonhee and Choi, Edward},
  year={2024}, eprint={2403.15879}, archivePrefix={arXiv}}
@misc{zhu2026verifying,
  title={Verifying Text-to-SQL Queries under Changing Business Semantics},
  author={Zhu, Genliang and Chen, Xiaobo and Wang, Ziyuan and Wang, Chu},
  year={2026}, eprint={2610.41090}, archivePrefix={arXiv}}
@article{chen2025rts,
  title={Reliable Text-to-SQL with Adaptive Abstention},
  author={Chen, Kaiwen and Chen, Yueting and Koudas, Nick and Yu, Xiaohui},
  journal={Proc. ACM Manag. Data (SIGMOD)}, volume={3}, number={1}, year={2025},
  doi={10.1145/3709719}}
@misc{somov2025confidence,
  title={Confidence Estimation for Error Detection in Text-to-SQL Systems},
  author={Somov, Oleg and Tutubalina, Elena}, year={2025},
  eprint={2501.09527}, archivePrefix={arXiv}}
@misc{ramachandran2024calibration,
  title={Text-to-SQL Calibration: No Need to Ask -- Just Rescale Model Probabilities},
  author={Ramachandran, Ashwin and Sarawagi, Sunita}, year={2024},
  eprint={2411.16742}, archivePrefix={arXiv}}
@misc{entezari2025confidence,
  title={Confidence Estimation for Text-to-SQL in Large Language Models},
  author={Entezari Maleki, Sepideh and Pourreza, Mohammadreza and Rafiei, Davood},
  year={2025}, eprint={2508.14056}, archivePrefix={arXiv}}
@inproceedings{liu2025scf,
  title={Calibrating LLMs for Text-to-SQL Parsing by Leveraging Sub-clause Frequencies},
  author={Liu, Terrance and Wang, Shuyi and Preotiuc-Pietro, Daniel and Chandarana, Yash and Gupta, Chirag},
  booktitle={EMNLP}, year={2025}, note={arXiv:2505.23804}}
@misc{richardson2026predicts,
  title={What Predicts Correctness in Text-to-SQL? A Selective-Prediction Study},
  author={Richardson, Robert}, year={2026}, eprint={2607.06799}, archivePrefix={arXiv}}
@misc{song2026sentinel,
  title={Trajectory-Derived Confidence for Reliable, Resource-Aware Clinical Text-to-SQL Agents},
  author={Song, Mincheol Daniel and Ward, Joshua and Jung, Jake and Cheng, Guang},
  year={2026}, eprint={2610.04156}, archivePrefix={arXiv}, note={NeurIPS 2026 Workshop RAAAI}}
@misc{shukla2026tracesql,
  title={TraceSQL: Traceable Answerability Estimation for Reference-Free Text-to-SQL Verification},
  author={Shukla, Neelesh Kumar and Panda, Debasmita and Bhaduri, Srutanik and Banerjee, Aditya and Rangarajan, Vasu and Krishnamurthy, Viji},
  year={2026}, eprint={2608.17795}, archivePrefix={arXiv}}
@article{zhang2025evoschema,
  title={EvoSchema: Towards Text-to-SQL Robustness against Schema Evolution},
  author={Zhang, Tianshu and Qian, Kun and Sahai, Siddhartha and Tian, Yuan and Garg, Shaddy and Sun, Huan and Li, Yunyao},
  journal={PVLDB}, volume={18}, year={2025}, note={arXiv:2603.10697}}
@misc{dong2024practiq,
  title={PRACTIQ: A Practical Conversational Text-to-SQL dataset with Ambiguous and Unanswerable Queries},
  author={Dong, Mingwen and Kumar, Nischal Ashok and Hu, Yiqun and Chauhan, Anuj and Hang, Chung-Wei and Chang, Shuaichen and Pan, Lin and Lan, Wuwei and Zhu, Henghui and Jiang, Jiarong and Ng, Patrick and Wang, Zhiguo},
  year={2024}, eprint={2410.11076}, archivePrefix={arXiv}}
@misc{rai2024transparency,
  title={Understanding the Effect of Algorithm Transparency of Model Explanations in Text-to-SQL Semantic Parsing},
  author={Rai, Daking and Weiland, Rydia R. and Herrera, Kayla M. G. and Shaw, Tyler H. and Yao, Ziyu},
  year={2024}, eprint={2410.16283}, archivePrefix={arXiv}}
@inproceedings{tian2024sqlucid,
  title={SQLucid: Grounding Natural Language Database Queries with Interactive Explanations},
  author={Tian, Yuan and Kummerfeld, Jonathan K. and Li, Toby Jia-Jun and Zhang, Tianyi},
  booktitle={UIST}, year={2024}, doi={10.1145/3654777.3676368}}
@misc{ipeirotis2025nlidb,
  title={Natural Language Interfaces for Databases: What Changes for SQL-Literate Users?},
  author={Ipeirotis, Panos and Zheng, Haotian}, year={2025}, eprint={2511.14718}, archivePrefix={arXiv}}
@misc{ai2026spc,
  title={Bounded Semantic Planning and Deterministic Compilation for Reliable Enterprise Text-to-SQL},
  author={Ai, Yi}, year={2026}, eprint={2608.16663}, archivePrefix={arXiv}}
@inproceedings{pourreza2023dinsql,
  title={DIN-SQL: Decomposed In-Context Learning of Text-to-SQL with Self-Correction},
  author={Pourreza, Mohammadreza and Rafiei, Davood}, booktitle={NeurIPS}, year={2023}}
@inproceedings{wang2025macsql,
  title={MAC-SQL: A Multi-Agent Collaborative Framework for Text-to-SQL},
  author={Wang, Bing and others}, booktitle={COLING}, year={2025}}
@misc{talaei2024chess,
  title={CHESS: Contextual Harnessing for Efficient SQL Synthesis},
  author={Talaei, Shayan and Pourreza, Mohammadreza and Chang, Yu-Chen and Mirhoseini, Azalia and Saberi, Amin},
  year={2024}, eprint={2405.16755}, archivePrefix={arXiv}}
@misc{pourreza2024chase,
  title={CHASE-SQL: Multi-Path Reasoning and Preference Optimized Candidate Selection in Text-to-SQL},
  author={Pourreza, Mohammadreza and others}, year={2024}, eprint={2410.01943}, archivePrefix={arXiv}}
@inproceedings{askari2025magic,
  title={MAGIC: Generating Self-Correction Guideline for In-Context Text-to-SQL},
  author={Askari, Arian and Poelitz, Christian and Tang, Xinye}, booktitle={AAAI}, year={2025}}
@misc{deng2025reforce,
  title={ReFoRCE: A Text-to-SQL Agent with Self-Refinement, Consensus Enforcement, and Column Exploration},
  author={Deng, Minghang and Ramachandran, Ashwin and Xu, Canwen and Hu, Lanxiang and Yao, Zhewei and Datta, Anupam and Zhang, Hao},
  year={2025}, eprint={2502.00675}, archivePrefix={arXiv}}
@inproceedings{saparina2024ambrosia,
  title={AMBROSIA: A Benchmark for Parsing Ambiguous Questions into Database Queries},
  author={Saparina, Irina and Lapata, Mirella}, booktitle={NeurIPS Datasets and Benchmarks}, year={2024}}
@misc{ding2025ambisql,
  title={AmbiSQL: Interactive Ambiguity Detection and Resolution for Text-to-SQL},
  author={Ding, Zhongjun and Lin, Yin and Zeng, Tianjing and Zhu, Rong and Ding, Bolin and Zhou, Jingren},
  year={2025}, eprint={2508.15276}, archivePrefix={arXiv}}
@misc{lin2026premisesql,
  title={PremiseSQL: Evaluating Premise Critique and Abstention in Text-to-SQL Systems},
  author={Lin, Shuo and Li, Jinzhe and Guo, Chenlu and Li, Yanhan and Wu, Yuan and Chang, Yi},
  year={2026}, eprint={2610.22158}, archivePrefix={arXiv}}
@misc{ren2026latentrefusal,
  title={LatentRefusal: Latent-Signal Refusal for Unanswerable Text-to-SQL Queries},
  author={Ren, Xuancheng and Hu, Shijing and Lu, Zhihui and Huang, Jiangqi and Duan, Qiang},
  year={2026}, eprint={2601.10398}, archivePrefix={arXiv}}
@misc{liu2026oracle,
  title={Certified Against Which Oracle? Execution Labels Set the Reported Risk of Conformal Abstention for Text-to-SQL},
  author={Liu, Jiamiao and Qiao, Dewen and Zhang, Yu and Chen, Xuetao},
  year={2026}, eprint={2609.25938}, archivePrefix={arXiv}}
@inproceedings{narechania2021diy,
  title={DIY: Assessing the Correctness of Natural Language to SQL Systems},
  author={Narechania, Arpit and Fourney, Adam and Ramos, Gonzalo and Lee, Bongshin},
  booktitle={IUI}, year={2021}, doi={10.1145/3397481.3450667}}
@inproceedings{tian2023steps,
  title={Interactive Text-to-SQL Generation via Editable Step-by-Step Explanations},
  author={Tian, Yuan and Zhang, Zheng and Ning, Zheng and Li, Toby Jia-Jun and Kummerfeld, Jonathan K. and Zhang, Tianyi},
  booktitle={EMNLP}, year={2023}}
@misc{ning2024insights,
  title={Insights into Natural Language Database Query Errors: From Attention Misalignment to User Handling Strategies},
  author={Ning, Zheng and Tian, Yuan and Zhang, Zheng and Zhang, Tianyi and Li, Toby},
  year={2024}, eprint={2402.07304}, archivePrefix={arXiv}}
```

---

## 6. Queries

| # | Query | Where | What it turned up |
|---|---|---|---|
| 1 | TrustSQL benchmark reliable text-to-SQL abstention | WebSearch | TrustSQL arXiv:2403.15879 |
| 2 | "Verifying Text-to-SQL Queries under Changing Business Semantics" | WebSearch | arXiv:2610.41090 (valid); SpotIt |
| 3 | abs/2610.41090; html/2610.41090 | WebFetch, curl | Seed metadata and full text |
| 4 | html/2403.15879v6 | WebFetch | TrustSQL full text |
| 5 | text-to-SQL selective prediction abstention calibration confidence LLM 2025 | WebSearch | 2501.09527, 2607.06799, 2508.14056; misattributed "Somov & Tutubalina SIGMOD" |
| 6 | calibration of text-to-SQL confidence "know when" SQL generation uncertainty | WebSearch | 2411.16742, 2505.23804 |
| 7 | Somov Tutubalina "Reliable text-to-SQL with adaptive abstention" SIGMOD | WebSearch | Corrected: RTS is by Chen, Chen, Koudas, Yu |
| 8 | TrustSQL Lee Chay Cho Choi ICLR 2025 penalty-based scoring | WebSearch | No venue confirmation |
| 9 | DIY assessing correctness NL2SQL Narechania IUI 2021 | WebSearch | DIY metadata; Ning TiiS |
| 10 | user study explanations help users detect errors text-to-SQL 2024 2025 | WebSearch | Rai et al. 2410.16283; SQLucid; STEPS |
| 11 | SQLucid UIST 2024 ... | WebSearch | SQLucid metadata |
| 12 | human-centered text-to-SQL trust verification user study 2025 ... | WebSearch | Ipeirotis & Zheng 2511.14718; 2511.13907 |
| 13 | Ning empirical study NL interfaces SQL user study ... | WebSearch | Ning et al. IUI 2023 / TiiS 2024 |
| 14 | AmbiSQL ambiguity text-to-SQL interactive clarification arXiv | WebSearch | AmbiSQL, EIG disambiguation, PleaSQLarify, BIRD-INTERACT |
| 15 | AMBROSIA ...; PRACTIQ ... | WebSearch | Both benchmarks |
| 16 | text-to-SQL missing foreign keys join path uncertainty confidence undocumented database (extended) | WebSearch | CORE-T, EviLink, DexterSQL, vendor blogs; no join-confidence abstention |
| 17 | text-to-SQL schema evolution drift robustness confidence abstention evolving database 2025 2026 (extended) | WebSearch | EvoSchema; Same Data, Different Schemas; TRUST-SQL (2603.16448, not checked) |
| 18 | text-to-SQL reward model verifier process reward ... Reward-SQL | WebSearch | Reward-SQL; Graph-Reward-SQL (not checked) |
| 19 | arXiv API id_list (two batches, 32 IDs) | export.arxiv.org | Metadata and abstracts for section B |
| 20 | ReFoRCE text-to-SQL agent ... Spider 2.0 | WebSearch | ReFoRCE versions |
| 21 | arXiv 2026 text-to-SQL abstention unanswerable detection confidence "abstain" schema linking evidence (extended) | WebSearch | Sentinel, LatentRefusal, PremiseSQL, Query Carefully, conformal-oracle paper |
| 22 | text-to-SQL explanation provenance decision trace auditability enterprise trust 2026 arXiv (extended) | WebSearch | TraceSQL, SPC, ScenarioBench, survey 2611.00171 |
| 23 | openreview TrustSQL "Benchmarking Text-to-SQL Reliability" accepted | WebSearch | No acceptance record found |
| 24 | text-to-SQL inferred joins inclusion dependency confidence verification abstain undeclared foreign keys LLM (extended) | WebSearch | 2606.03145; 2608.07946 (SNIPPET, not checked); EDBT'26 schema-linking analysis (not checked); no inferred-join abstention work |
| 25 | Semantic Scholar /paper/arXiv:{2403.15879, 2501.10858, 2411.16742, 2410.11076, 2409.06178}/citations | api.semanticscholar.org | **FAILED (HTTP 429)**; citation chase not checked |
| 26 | Full-text downloads: arxiv.org/html/{2603.10697, 2607.06799, 2411.16742, 2505.23804, 2508.14056, 2511.14718, 2410.11076, 2608.17795, 2610.04156, 2610.22158}; pdf/2608.16663 | curl + local text extraction | Full reads in section 2A |

Not checked: forward citations; venues for TrustSQL, PRACTIQ and Ramachandran; full SHAP table in TraceSQL; Graph-Reward-SQL; TRUST-SQL (2603.16448); the EDBT'26 schema-linking analysis; 2608.07946.
