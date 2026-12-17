# ARGUS research study: executive summary (10 Dec 2026)

**Files:**
- `01_codebase_audit.md`: what the code really does, plus real measurements
- `02_related_work.md`: the literature, with an overlap matrix
- `03_gap_analysis.md`: gaps, scored
- `04_paper_angles.md`: recommended papers and plan
- `lit/`: full per-paper notes
- `search_log.md`, `references.bib`
- `experiments/`: scripts and raw results

## What we have
- A clean, tested, deterministic system (~10k lines of Python; **205 tests pass**).
- Undeclared-FK inference, a hypothesis memory, structural drift detection (PostgreSQL event trigger → `pg_notify`, SQLite fingerprints), schema retrieval, and a read-only guard.
- **First real results** (blind mode, FKs hidden): join discovery reaches **P 0.93 / R 0.83 on Spider dev** and **P 0.71 / R 0.64 on BIRD dev**. The README's "1.000/1.000" was measured on 4 hand-built replicas, not on Spider.
- **Not run:** LLM SQL generation (no API key, by choice) and the PostgreSQL live listener (no Postgres here). ARGUS has **no execution-accuracy results yet**.
- **Honest code issues:**
  1. Memory is *write-only* at answer time: refuted or stale joins are still given to the LLM.
  2. SQLite drift triggers a *full* re-exploration.
  3. "Confirmed" just means "the SQL ran".
  4. Invalidation is per table.

## What's already taken (don't claim these)
- **Persistent Text-to-SQL memory:** MEM-SQL, SDAM, AgentSM, and especially *Living Context Graphs* (Nov 2026), which already infers relationships, keeps confidence states, and invalidates entries after failures.
- **Data-validated FK discovery, including the "small integer keys match by coincidence" problem:** Zhang et al. PVLDB 2010. Also DBAutoDoc, NVIDIA Auto Ontology, LLM-FK.
- **Dependency-tracked invalidation as a technique:** the PostgreSQL plan cache, PRISM++, ToMAS.
- **Fine-grained invalidation and verify-on-read for general agents:** Invalidation Contracts, DCM/StaleWorld.
- **NVIDIA Auto Ontology:** covers the "explore an undocumented DB and build a semantic graph" framing. It re-ingests the catalog every 24 h. Since 6 Dec 2026 it flags certified SQL whose tables or columns were renamed or dropped, but it never re-tests inferred joins or detects data drift.

## The best gaps (evidence in `03`)
1. **G1 + G2 + G8: keeping self-learned knowledge and cached answers true as the database changes.**
   - No Text-to-SQL paper does this. MEM-SQL, Cook et al. and SQL Query Engine name it as open, and no product does it automatically (see Vanna issue #724).
   - **We measured the failure ourselves:**
     - ARGUS's detector caught **0 of 74** data-only changes on Spider.
     - Up to **14.5%** of cached answers silently changed while their meaning stayed the same.
     - One table rename broke **48%** of cached queries.
     - Per-table invalidation discards **2.9× (Spider) / 6.5× (BIRD)** more cached queries than needed (median).
2. **G3: a benchmark that is undocumented AND evolves over a timeline with interleaved questions.** None exists; the closest are CL-Bench, SynthCorp, EvoSchema and BEAVER.
3. **G4: abstention driven by how strong the evidence is for inferred joins.** It exists only with declared keys (Sentinel, TraceSQL).

## Recommended angle
**"Stale Joins, Silent Answers": dependency-scoped, dual-trigger maintenance of self-inferred Text-to-SQL knowledge on evolving, undocumented databases.**
- **What it is:**
  - DB-pushed DDL events plus statistical re-checks for data drift.
  - Column-level dependency index over both hypotheses and cached SQL.
  - Rename/split repair.
- **How it's evaluated:** on Spider/BIRD with hidden FKs and change timelines. Metrics: invalidation precision/recall, stale-answer rate, cost, and accuracy over time.
- **Baselines:** no-memory, static memory, full re-exploration, per-table, failure-triggered (LCG-style) and verify-on-read (DCM-style).
- **Fit:** most of it reuses existing ARGUS code, and the core metrics need **no LLM**.
- **Benchmark paper:** the timeline benchmark (Angle 2) can be released alongside or separately.
- **Biggest risk is being scooped.** Three close papers appeared in Sep–Nov 2026. Post the measurement study on arXiv within ~4 weeks.

## Caveats
- Areas d (semantic layers) and part of e/g were cut short by API limits. Those parts are marked "not checked", and area d's query log was lost.
- BIRD drift results cover only 3 of 11 DBs. The run stopped when the disk filled up (a script bug, now fixed). Re-run it with at least 5 GB free.
- Some BIRD "false positive" FKs are real joins that BIRD doesn't declare, so BIRD precision is a lower bound.
- Re-run the key searches before submission; this field changes monthly.
