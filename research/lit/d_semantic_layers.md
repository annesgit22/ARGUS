# (d) Semantic layers, ontologies, KGs and business-metric grounding for Text-to-SQL

Literature notes for the ARGUS research-gap study. Compiled 2026-12-10. **In progress.**
Access levels: FULL = full text/code read; ABSTRACT = abstract/landing page only; COULD NOT ACCESS; UNVERIFIED.

---

## 1. NVIDIA Auto Ontology (seed item)

- **Repo:** https://github.com/NVIDIA/auto-ontology (access level: FULL — README, docs/architecture.md, plus targeted source files read via the GitHub API on 2026-12-10)
- **Licence:** Apache-2.0 (GitHub API `license.spdx_id = Apache-2.0`; README "License" section). SPDX headers read "Copyright (c) 2024-2026" in the README template, "2026" in the actual files.
- **Dates (from GitHub API):**
  - Earliest commit in history: `f64d0ba` "Initial commit", **2026-04-06T07:28:02Z** (page 1800 of 1800 commits on `main`).
  - GitHub repo `created_at`: **2026-04-27T21:45:56Z**.
  - The project was previously called "GSF": commit "Rename GSF to Auto Ontology (#295)" dated **2026-09-23** (the earliest commit touching `semantic_fk.py` and `test_incremental_ingest.py` on the current path).
  - GitHub releases: only **v1.3.0 (2026-11-24)** and **v1.4.0 (2026-12-09)**. The v1.3.0 notes say they cover "everything since 1.1.0 (October 2026)", so 1.1.0/1.2.0 exist but are not GitHub releases (images published to NGC).
  - Repo stats at time of reading: ~19.8k stars, ~1.8k forks, 1,800 commits.
- **Paper:** none found. No arXiv paper or technical report is linked from the README (see query log). Evaluation code lives in a sibling repo `NVIDIA/auto-ontology-eval` (NeMo Gym harness).

### What it is (in its own words)
> "NVIDIA Auto Ontology is an open library that drafts an ontology from existing context (schemas, metadata, query history), reconciles definitions across systems, and serves it to any agent harness through MCP, CLI, and API. ... Structured data analytics (text-to-SQL) is the first use case" (README).

> "The *Auto* in the name covers the first draft. Expert edits and certification remain essential, especially for business logic that schemas and metadata don't capture" (README).

### Inputs
| Input | Required |
|---|---|
| Tables, columns, views, primary keys, declared foreign keys per connection | Yes |
| Query history (where the engine exposes it, e.g. Snowflake `QUERY_HISTORY`) | No |
| Custom analyses (saved SQL) | No |
| Prior ontologies / semantic models as Apache Ossie YAML | No |
| Live data access for profiling (sampling up to 1,000 rows/table, distinct values, null checks) | Needed for profiling and FK validation |
| Model endpoints for 4 roles: REASONING, NON_REASONING, EMBED, RERANK (default NVIDIA Nemotron 3.5 NIMs; any OpenAI-compatible endpoint) | Yes |
| Glossary definitions & custom prompts (Settings -> Semantic Input) — injected into the answering agent's system prompt | No |

Connectors: README lists 13 engines (PostgreSQL, MySQL, Oracle, Databricks, Snowflake, ClickHouse, Trino, BigQuery, Kyuubi, HeavyDB, Microsoft Fabric, DuckDB, SQLite) although the text says "12" and the diagram "11" — internal inconsistency in the docs.

### Outputs
- An ontology stored in Postgres (+ pgvector embeddings) with six element types: **Concept/Term** (description, synonyms), **Mapping** (column attributes tying terms to tables/columns), **Relationship** (joins incl. bridge tables: "declared keys, plus inferred links confirmed against the data"), **Metric** ("SQL attributes: reviewed SQL under a term"), **Lineage**, **Certification** (README table "How it works").
- Import/export as **Apache Ossie YAML** (open semantic-model exchange standard; Ossie hosts a converter for Auto Ontology).
- A ReAct text-to-SQL agent (tools `retrieve`, `run_sql`, `submit`, optional `grep`, `ask_user`, `predict`) returning answer + SQL + steps (+ chart); REST API (SSE) and a read-only MCP server (`check_readiness`, `search_terms`, `get_term`, `get_term_columns`, `get_term_sql_attributes`, `get_sql_attribute`, `describe_table`, `check_answerable`, `ask_question`).

### Pipeline (docs/architecture.md, "Generate an ontology")
1. **Catalog ingest** (SQL): extract tables, columns, keys, views, query history; optional PII tagging (rules then LLM); embed tables/columns.
2. **Per-table pass**: SQL profiling (sample <=1,000 rows; column marked unique when >=95% sampled values distinct; distinct values of low-cardinality columns; all-NULL detection; date-format rules) -> **LLM finds foreign-key candidates and junction tables** (`semantic/fk_suggester.py`, "merged with declared keys") -> LLM column descriptions, term names, synonyms -> embed terms -> (off by default) derived-metric SQL attributes.
3. **Cross-table pass**: group schema copies (`OLD_ROOMS`, `NEW_ROOMS`) into "term families" (rules) -> **semantic FK resolution**: "declared key first; otherwise embedding search and an LLM pick, confirmed by comparing the two columns' distinct values, then a shortlist of keys whose values hold the column's. An inferred link is stored only if joining the two columns returns a row" (`semantic/semantic_fk.py`) -> LLM chooses one default join per group of alternative links -> attach unlinked FK columns -> SQL attributes (metrics) suggested from up to 10 expressions per term in query history ("Usage ranking isn't active yet, so these are the first 10 found") -> bridge-table SQL attributes (LLM + reranker) -> column-attribute descriptions.
4. **Certify**: humans test the draft with questions, edit, certify. "Certifying ... marks it as reviewed in the UI and in search results. It doesn't change how the agent retrieves."

### Does it infer joins? **Yes.**
LLM-proposed FK candidates + embedding search, validated against data by distinct-value containment and a non-empty join check (on by default, flag `SEMANTIC_FK_VALIDATION_ENABLED`). Junction/bridge tables detected. At query time `retrieve` returns join paths (`find_join_path`). No published precision/recall figures for the FK inference were found in the README/docs.

### Does it handle schema change? **Partially — catalog yes, semantic layer only weakly.**
Evidence:
- Re-ingest is scheduled: "Catalog ingest runs in the ingestion service at startup, every 24 hours, and whenever a connection is added. Semantic compilation ... runs at startup, every 24 hours, and on demand." (architecture.md)
- **Catalog diffing is incremental**: `auto_ontology/catalog/tests/test_incremental_ingest.py`: "``update_diff_from_existing_schema`` decides which tables and columns are added, dropped and updated on every scheduled re-ingest". Tests cover dropped tables, dropped/added columns, retyped columns ("The column keeps its identity; only data_type changes"), new schemas.
- **Renames are not tracked**: same test file: "Rename is indistinguishable from drop+add at the catalog level. Worth pinning: it means any curation attached to the old column — a description, a ColumnAttribute — does not follow the rename."
- **Semantic layer is not re-derived for changed tables**: "Each compilation processes only tables that don't have a term yet, so terms you've edited are kept." and "every compilation re-selects which semantic foreign key each join uses" (architecture.md). I.e. an existing table whose columns change keeps its old term; new tables get compiled. To regenerate, the user must "reset the semantic layer".
- **Embeddings are diffed**: `utils/catalog_embed_sync.py`: "a row whose stored text differs is changed -- embed it and replace the old one; a stored row with no counterpart is gone -- delete it".
- **Metric (SQL attribute) drift detection — added 2026-12-06** (commit "Track reviewed SQL attribute bindings and hide definitions the catalog no longer ..."): `auto_ontology/dal/sql_attribute_reviews.py` — "Compare the last explicitly reviewed SQL bindings with the live catalog." It flags a certified metric as `incompatible` when a bound table "is no longer in the catalog", "moved or was renamed", a column "was renamed to ...", or "changed type from X to Y", and refuses copies of the stale SQL (`incompatible_reviewed_sql`). This is the closest thing to "metric-definition drift" handling found in any system in this survey — but it is syntactic binding drift (catalog identity/type), not semantic drift (e.g. a column's meaning or value distribution changing, or an FK relationship ceasing to hold).
- No evidence of: re-validating previously inferred FKs when data changes, versioned ontology history, confidence decay of hypotheses, or drift detection on data distributions. (Searched code for "drift", "stale", "incremental", "schema change"; only the above hits were substantive.)

### Evaluation claims
- README: "On public benchmarks, Auto Ontology leads BIRD-Interact and BEAVER" (badges "#1 on the BEAVER leaderboard", "#1 on the BIRD-Interact leaderboard").
- v1.3.0 release notes (2026-11-24), "Benchmark highlights (BEAVER, Claude Opus 5.5)": "Accuracy: up to 20% higher; Token consumption: 4x lower overall; Cache hit rate: 82% of tokens served from cache; ... 2x fewer model calls" — this compares the new ReAct agent against the previous LangGraph implementation, not ontology vs no ontology. "ranked first on BEAVER, and first on both BIRD-Interact-A and BIRD-Interact-C".
- No peer-reviewed numbers; no ablation of the ontology vs schema-only published in the repo README. Not independently verified here.

### Relevance to ARGUS
Very high overlap on: undeclared-FK inference with data validation, a persisted semantic graph, LLM-generated descriptions, serving to agents via MCP. Differences ARGUS can claim (to be verified against ARGUS's own implementation):
1. Auto Ontology treats schema evolution as catalog maintenance; the *semantic* layer is compile-once-per-table (only tables without a term are compiled), renames lose curation, and inferred FKs are not re-tested over time as hypotheses.
2. No explicit hypothesis store with confidence/evidence/provenance and revision; certification is a human boolean.
3. No evaluation on evolving schemas; evaluation is on static BIRD-Interact/BEAVER.
4. Its drift detection (Dec 2026) covers only certified SQL attributes and only identity/type changes.

### Independent evaluation of Auto Ontology (from OntologyBench, arXiv:2612.10226, 2026-12-07)
OntologyBench evaluated Auto Ontology as one of two "dedicated ontology builders" (with OGDA). Auto Ontology "imports raw files into DuckDB and compiles an Ossie ontology via an embedding- and reranker-assisted metadata pipeline". Per-metric T1 breakdown (Table 14): semantic-join score (Joinsem) 0.399–0.429 for Auto Ontology vs 0.552–0.565 for OGDA and 0.613–0.704 for Claude Code; Auto Ontology scores 0.000 on attributes, metrics, conditional mappings, hierarchies and constraints. The authors: "Auto Ontology covers raw columns broadly but struggles with concept binding and S-layer semantics"; "Auto Ontology occupies the lowest-cost corner". Note: this tests Auto Ontology on raw files imported to DuckDB, not its native database-connector setting, and with non-default LLMs.

