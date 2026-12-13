# ARGUS

**Agentic Self-Exploring Database Intelligence for Autonomous Query Generation**

Text-to-SQL systems assume a schema that is fully documented and does not change.
Real databases are neither. ARGUS explores an undocumented database on its own,
records what it learns as testable hypotheses, reuses that knowledge on later
questions, and revises it only when the database contradicts it.

Works on **SQLite** (which is how BIRD and Spider ship) and **PostgreSQL**.
SQL generation uses **DeepSeek V4 Flash** through its OpenAI-compatible API.

---

## What is built

This repository implements the deterministic half of the system in full, plus a
web interface over all of it. The deterministic agents need no API key and are
fully reproducible.

| Agent | Kind | Status |
|---|---|---|
| Database exploration | Deterministic | Complete |
| Schema graph & memory | Deterministic | Complete |
| Schema drift detection | Deterministic | Complete |
| Schema-RAG retrieval | Deterministic (BM25 + graph) + FAISS vector rescue | Complete |
| Orchestrator / pipeline | Deterministic | Complete |
| SQL generation | LLM | Complete — needs an API key |
| Validation & self-correction | Hybrid | Complete |
| Reasoning & decision trace | Hybrid | Complete |

The test suite runs offline, with no API key (PostgreSQL-only tests skip
themselves when no server is reachable):

```bash
pytest tests/ -q
```

---

## Quick start

```bash
pip install -r requirements.txt

# Optional: enable SQL generation
cp .env.example .env        # then paste your DEEPSEEK_API_KEY

# Build a small undocumented database to try it against
python -m argus demo --path demo_sales.sqlite

python -m argus explore demo_sales.sqlite   # see what it discovers
python run.py                               # web UI at http://127.0.0.1:8000
```

Without an API key, exploration, the schema graph, persistent memory, drift
detection, and the whole UI still work. Only SQL generation is disabled, and the
interface says so.

---

## The problem, concretely

Give ARGUS a database whose foreign keys were never declared:

```sql
CREATE TABLE customers   (customer_id INTEGER PRIMARY KEY, customer_name TEXT, ...);
CREATE TABLE orders      (order_id INTEGER PRIMARY KEY, customer_id INTEGER, ...);
CREATE TABLE order_items (line_id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, ...);
CREATE TABLE employees   (employee_id INTEGER PRIMARY KEY, manager_id INTEGER, region_code TEXT, ...);
```

Nothing tells the system how these connect. It works it out:

```
$ python -m argus explore demo_sales.sqlite

sales  (sqlite)
  6 tables, 23 columns, 55 rows
  explored in 0.04s, fingerprint 6bef347bfded7e2ad54f2814b7b72a10
  34 hypotheses written to memory

RELATIONSHIPS  (0 declared, 5 inferred)
  employees.region_code->regions.region_code                 [inferred 0.98]
  order_items.order_id->orders.order_id                      [inferred 0.78]
  order_items.product_id->products.product_id                [inferred 0.78]
  orders.customer_id->customers.customer_id                  [inferred 0.78]
  employees.manager_id->employees.employee_id                [inferred 0.66]
```

All five, including the self-reference. No false positives.

---

## How relationship discovery works

This is the algorithm the rest of the system rests on, so it is worth
understanding.

### 1. Narrow the candidates

A column can only be on the **referenced** side of a foreign key if it is
effectively unique — declared unique, a single-column primary key, or measured
to have exactly one distinct value per non-null row. On a table too large to
profile in full, a column that is unique *in the sample* is re-measured over the
whole table before it is accepted, so a column that repeats later on is never
mistaken for a key. Views are profiled (they can still be queried) but never
take part in inference — every column a view copies is trivially "included" in
its source table — and PostgreSQL partitions are folded into their partitioned
parent rather than listed as tables of their own. Candidate pairs are then
filtered on type compatibility and on domain size: a child column with more
distinct values than its candidate parent cannot possibly be contained in it.

### 2. Measure inclusion

For each surviving pair, ARGUS samples distinct values from both columns and
computes the **inclusion coefficient** — the fraction of the child's distinct
values that appear in the parent's. Values are normalised first, so `1`, `1.0`,
and `"007"` all compare equal, and text is trimmed and case-folded; this is what
lets it match an integer key in one table against the same key stored as text in
another. A parent too large to hold in memory is checked inside the database
with the *same* normalisation (on SQLite, the very same Python function,
registered as a SQL function; on PostgreSQL, an equivalent SQL expression), so a
pair never passes on one path and fails on the other.

Samples are reproducible. A column with more distinct values than the sample
holds is sampled in a fixed pseudo-random order (a hash of each value), not in
scan order — which on PostgreSQL varies with parallel and synchronized scans —
and not lowest-first, which would make any child look included in any dense key
range starting at 1.

### 3. Correct for coincidence — the part that matters

Inclusion alone produces garbage, and this is the failure mode most naive
implementations ship with. A surrogate primary key numbered 1..8 contains *any*
small set of integers in that range. Two unrelated tables that both number their
rows from 1 look like a perfect foreign key.

So ARGUS measures the **density** of the parent's value domain. Where the parent
is a dense integer sequence — every surrogate key ever — a full inclusion is
arithmetic, not evidence, and its weight is halved. Where the parent holds text
codes, sparse identifiers, or UUIDs, values genuinely do not collide by accident
and inclusion is scored at face value.

That single correction is the difference between:

```
employees.manager_id -> customers.customer_id      conf 0.66   ← wrong, but scored high
```

and:

```
employees.manager_id -> employees.employee_id      conf 0.66   ← right
```

### 4. Weigh the naming evidence

When inclusion is discounted, names decide. Identifiers are tokenised
(`customerID` → `customer, id`), singularised (`customers` → `customer`), and
scored against the parent table and column. The scoring turns on *distinguishing*
tokens — what is left after stripping generic key words. In `manager_id` the
signal is "manager", not "id"; two tables that both call their key `id` tell you
nothing at all, and are scored accordingly.

A hierarchy vocabulary (`manager`, `parent`, `supervisor`, `predecessor`, …)
recognises self-references, which is how `employees.manager_id` finds its way
back to `employees.employee_id`.

### 5. Score, then prune

```
confidence = 0.45 × (inclusion × coincidence_factor)
           + 0.42 × name_similarity
           + 0.08 × parent_uniqueness
           + 0.05 × type_compatibility
```

with penalties for a child column that is its own table's surrogate primary key
(it was generated locally, not borrowed — unless the names match exactly, as in a
1:1 extension table), for tiny child domains, and for sampled rather than exhaustive
comparisons. Only the best parent per child column survives, and when `A.x → B.y`
and `B.y → A.x` both pass, only the stronger direction is kept.

Every threshold, weight, and penalty in this pipeline is configurable through
`.env` (see [Configuration](#configuration)); the defaults are the calibrated
values shown above.

### Measured results

Against four faithful replicas of real Spider schemas — `concert_singer`,
`pets_1`, `network_1`, `employee_hire` — built **without** foreign key
declarations and scored against the declarations Spider actually ships:

```
$ python -m argus bench discovery /path/to/spider

spider: relationship discovery over 4 database(s)
  precision 1.000   recall 1.000   f1 1.000
  tp=12  fp=0  fn=0
```

`network_1` is the adversarial one: its key column is called `ID` and the columns
referencing it are `student_id`, `friend_id`, and `liked_id`. There is no exact
name match to lean on, and all the values are integers.

On the full benchmarks, exploring blind (declared keys hidden) and scored
undirected against the keys each database declares:

| Benchmark | Databases | Precision | Recall | F1 |
|---|---|---|---|---|
| Spider (train + dev) | 166 | 0.871 | 0.763 | 0.814 |
| Spider test, databases unseen in train/dev | 40 | 0.886 | 0.892 | 0.889 |
| BIRD dev | 11 | 0.728 | 0.644 | 0.684 |

Most remaining misses are structural rather than threshold-limited: references to
non-unique columns (BIRD's `european_football_2` player slots), naming with no
signal (`student_club`'s `link_to_*` columns), and composite keys (see Known
limitations). Benchmark ground truth also understates precision: Spider and BIRD
leave some genuine relationships undeclared, and those count as false positives.

---

## Persistent schema memory

Everything the explorer derives is written to a local SQLite store as a
**hypothesis**: a statement, its evidence, a confidence, and a status.

```
proposed  → inferred from evidence, never yet exercised by a query
confirmed → a query that relied on it executed successfully
refuted   → queries that relied on it failed, twice, in ways that implicate it
stale     → the schema changed underneath it; it must be re-derived
```

"Relied on" is read from the SQL itself, not from the tables it touched: a
relationship is confirmed only when the query actually equates its two columns
(in `JOIN ... ON`, `WHERE`, `USING`, or an `IN (SELECT ...)` semi-join, parsed
with `sqlglot`). A query that merely reads `orders` and `customers` does not
vouch for every edge between them. Likewise a failure refutes only what it
names: `no such column: o.cust_ref` refutes a believed join on `cust_ref`,
while a bad column in the `SELECT` list refutes nothing.

Confidence moves with use. A successful query nudges the hypotheses it depended
on upward; a `no such column` failure nudges them down. A **syntax error or a
timeout changes nothing** — those say the SQL was wrong, not that the schema
knowledge was. A belief only flips to `refuted` after failing twice, because one
failed query is weak evidence.

Re-exploring keeps both kinds of knowledge. An inferred belief takes the freshly
inferred confidence *plus* its execution history (+0.02 per confirmation, −0.15
per refutation), and keeps the `confirmed`/`refuted` status queries gave it — so
a refutation is not erased by the next exploration, and a confirmation no longer
pins a belief whose evidence has weakened. Beliefs read from the catalog stay
authoritative, and a `stale` belief is re-derived from fresh evidence alone.

The second time you connect to the same database, exploration is skipped
entirely and knowledge is read back from memory.

---

## Drift detection

Persistent memory is only safe if the system notices when the database moves.
ARGUS reads the catalog — not the data — and hashes each table's structure.
When it does that depends on the database:

- **PostgreSQL (primary): pushed by the database.** A pair of event triggers
  send a `NOTIFY` on channel `argus_schema_drift` naming each table a DDL
  command touched. ARGUS `LISTEN`s on a read-only connection, diffs just those
  tables, and re-explores only the ones that actually changed; the rest of the
  schema knowledge is kept. Questions no longer read the catalog at all.
- **SQLite, or PostgreSQL without the triggers:** the catalog is re-read before
  every question. PostgreSQL also falls back to this while the listening
  connection is down.
- **At connect time**, memory is always checked against the catalog, since DDL
  committed while ARGUS was not running reached no listener.

ARGUS stays strictly read-only, so it never creates the triggers itself.
Installing them is a one-time step for a database administrator (superuser),
per database:

```
$ python -m argus drift-setup > argus_triggers.sql          # or use argus/sql/ directly
$ psql -U postgres -d olist -f argus/sql/postgres_drift_triggers.sql
$ python -m argus drift-setup postgresql://.../olist        # verify
localhost:olist: ARGUS event triggers are installed; drift is detected live.
```

`argus/sql/postgres_drift_triggers_uninstall.sql` removes them. Set
`ARGUS_LIVE_DRIFT=0` to keep the per-question check even when they exist.

Row counts and cell values are deliberately excluded from the fingerprint, so
ordinary inserts never read as drift. Added or dropped tables, added, dropped,
retyped, or re-keyed columns all do.

When drift is found, only the hypotheses touching changed objects are marked
stale. Knowledge about untouched tables survives. Additive changes (a new column,
a new table) invalidate nothing.

```
$ python -m argus drift demo_sales.sqlite
Schema drift detected: 1 table(s) dropped, 1 column(s) added.
  dropped tables: regions
  added columns: orders.discount
  4 hypotheses marked stale
```

The check costs milliseconds; a full re-exploration costs seconds to minutes.
That asymmetry is the point.

---

## Schema-RAG retrieval

Large schemas do not fit in a prompt. For each question ARGUS picks the slice
that question needs:

1. **Lexical scoring** — BM25 over each table's name, its column names, and a
   sample of its low-cardinality values. Values matter more than they look: a
   question about "Europe" only finds the `regions` table because `region_name`
   contains that string. A hint supplied with the question (BIRD's *evidence*,
   e.g. "hometown refers to city") is scored together with it, since it often
   names the columns the question only paraphrases.
2. **Graph expansion** — the top-scoring tables are seeds, and the relationship
   graph pulls in whatever a query would have to join *through*, up to two hops
   so a link table and the entity beyond it both arrive ("superpowers of 3-D
   Man": `superpower` → `hero_power` → `superhero`). A question about customers
   and products retrieves `orders` and `order_items` without ever naming them.
3. **Vector rescue** — a FAISS index over the same per-table documents, embedded
   with a deterministic hashing scheme (a stable BLAKE2b feature hash: no model
   download, fully offline, identical on every run). It only ever adds tables the
   first two stages missed, and only while there is still room under
   `max_tables`; it never reorders or removes what BM25 and graph expansion
   already selected. Being a bag of hashed tokens, it has **no notion of
   synonyms** — "buyer" and "customer" share nothing — so it can only re-weight
   lexical overlap. Measured on all 1,534 BIRD dev questions it added no table
   that BM25 and graph expansion had not already chosen; matching questions
   phrased in synonyms would need a learned embedding model.

BM25 and graph expansion stay deterministic and offline, which is what keeps
benchmark runs reproducible; the vector layer is additive on top of that, not
a replacement for it.

Retrieval is measured without any LLM (`bench/retrieval_suite.py`): the share of
questions for which every table the gold SQL reads reaches the prompt.

| | BIRD dev (1,534) | Spider dev (1,034) |
|---|---|---|
| One hop, question only | 96.4% | 99.6% |
| Two hops | 97.5% | 100% |
| Two hops + evidence hint (default) | **98.8%** | — (no evidence) |

---

## Safety: retrieval-only, enforced three times

ARGUS never modifies the database it explores, and this is not left to the model
to respect.

1. **Connection** — SQLite is opened with the `mode=ro` URI flag; PostgreSQL
   sessions run in `READ ONLY` transactions.
2. **Parser** — every statement is parsed with `sqlglot` and rejected unless it
   is a single SELECT. This catches writes hidden inside CTEs, statement
   stacking (`SELECT 1; DROP TABLE x`), and `PRAGMA` / `ATTACH`.
3. **Execution** — a row cap and a wall-clock timeout bound every query.

Ask it to drop a table and it will decline, and the table will still be there:

```
FAILED: Statement contains a non-read-only operation (DROP). ARGUS is retrieval-only.
```

---

## The query pipeline

```
drift_check ──→ retrieve ──→ generate ──→ reflect ──→ end
                    │
                    └── (no tables matched) ──→ end
```

Implemented as a real `langgraph.graph.StateGraph` (see `argus/orchestrator.py`,
`_build_pipeline`). Each node still has the plain `state -> partial state`
signature defined once on the orchestrator; a dependency-free engine with the
same interface also ships in `argus/pipeline.py` and is used automatically if
`langgraph` is not installed, so the deterministic half of the system never
hard-fails on a missing package. A node that raises does not crash the run; it
is recorded on the trace and the run stops with a partial result, on either engine.

`generate` contains the self-correction loop: the query is executed, and on
failure the database's own error message is fed back with a targeted repair hint
(a `no such column` error gets the actual column list; a timeout gets advice
about missing join conditions). Bounded by `ARGUS_MAX_CORRECTION_ATTEMPTS`.

`reflect` closes the learning loop, confirming or refuting the hypotheses the
query actually leaned on.

---

## The web interface

`python run.py` → http://127.0.0.1:8000

- **Ask** — question in, SQL out, with the result table, the reasoning, the join
  path, the assumptions, a confidence score, and the full decision trace.
- **Schema** — every table and column with row counts, distinct counts, null
  fractions, and example values. Click any discovered relationship to see the
  evidence behind it: inclusion percentage, name match, parent uniqueness, and a
  plain-English justification.
- **Graph** — the relationship graph. Solid edges are declared, dashed edges
  inferred, thickness is confidence. Drag nodes, pan, zoom.
- **Memory** — every hypothesis with its status, confidence, and confirmation
  count, plus the query history.
- **Pipeline** — the agent graph and the latest drift report.

Exploration runs on a background thread and reports progress, so a large database
does not freeze the page.

---

## Benchmarks

### Schema discovery (no API key needed)

```bash
python -m argus bench discovery /path/to/spider --out reports/spider.json
python -m argus bench discovery /path/to/bird   --out reports/bird.json
```

The explorer runs in **blind mode**: it ignores the foreign keys the benchmark
declares and derives everything from values and names, then is scored against
those declarations. Hiding them is what turns the benchmark into ground truth
rather than an answer sheet.

Add `--directed` to require the child/parent orientation to match, not just the
column pair.

### Execution accuracy (needs an API key)

```bash
python -m argus bench execution /path/to/bird --limit 100 --out reports/bird_exec.json
```

Runs the generated query and the gold query and compares result sets, tolerant of
column and row order. Questions are grouped by database so each one is explored
once and its knowledge reused across all of its questions — which is the whole
point of persistent memory, and what keeps a run affordable.

BIRD's `evidence` field is passed as a hint by default; `--no-evidence` turns
that off.

### Expected layouts

```
spider/                          bird/
  database/<db_id>/<db_id>.sqlite  dev_databases/<db_id>/<db_id>.sqlite
  dev.json                         dev.json
  tables.json  (ignored)           database_description/  (ignored)
```

`tables.json` and BIRD's column descriptions are ignored on purpose. ARGUS
derives the schema itself; that is the claim being tested.

---

## Command reference

```bash
python -m argus serve [--host H] [--port P]      # web UI
python -m argus explore <db> [-v]                # explore and report
python -m argus ask <db> "question"              # answer one question
python -m argus drift <db> [--dry-run]           # check for schema drift
python -m argus drift-setup [<db>] [--uninstall] # PostgreSQL trigger SQL / check
python -m argus memory [<db>]                    # inspect persistent memory
python -m argus bench discovery <root>           # score relationship discovery
python -m argus bench execution <root>           # score execution accuracy
python -m argus demo --path <file>               # build a sample database
```

Add `--json` to any command for machine-readable output.

Connection targets can be a path to a `.sqlite` file or a full URL:

```bash
python -m argus explore ./spider/database/concert_singer/concert_singer.sqlite
python -m argus explore "postgresql://user:pass@localhost:5432/warehouse"
```

---

## Layout

```
argus/
  config.py              settings, all overridable from .env
  models.py              typed schema/hypothesis/drift representations
  db.py                  connections, the read-only guard, safe execution
  pipeline.py            the state-graph runner
  orchestrator.py        wires the agents together; connect() and ask()
  cli.py                 command-line interface
  agents/
    naming.py            identifier tokenising and name-match scoring
    explorer.py          catalog introspection, profiling, FK inference
    schema_graph.py      NetworkX graph, join paths, neighbourhood expansion
    memory.py            persistent hypothesis store
    drift.py             structural fingerprinting and diffing
    retriever.py         Schema-RAG (BM25 + graph)
    vector_index.py      FAISS vector layer for Schema-RAG
    llm.py               DeepSeek client
    generator.py         SQL generation and self-correction
  benchmarks/
    loader.py            BIRD and Spider loading
    evaluate.py          discovery scoring and execution accuracy
  web/
    app.py               FastAPI backend
    static/index.html    the interface, single self-contained file
tests/
  fixtures.py            the sales test database, with and without FKs
  spider_fixtures.py     replicas of four real Spider schemas
  test_argus.py          core test suite
  test_findings.py       regression tests for the accuracy fixes
  test_live_drift.py     PostgreSQL DDL listener tests
bench/
  accuracy_suite.py      blind discovery scored on local SQLite/PostgreSQL databases
  retrieval_suite.py     Schema-RAG table recall on the BIRD dev questions
```

---

## Configuration

Every threshold is an environment variable; see `.env.example`. The ones worth
knowing:

| Variable | Default | What it does |
|---|---|---|
| `ARGUS_MIN_INCLUSION` | `0.85` | Minimum value-overlap to consider a pair at all |
| `ARGUS_MIN_FK_CONFIDENCE` | `0.55` | Minimum score to record a relationship |
| `ARGUS_DISTINCT_SAMPLE_LIMIT` | `5000` | Distinct values sampled per column |
| `ARGUS_FULL_SCAN_ROW_LIMIT` | `200000` | Above this, tables are profiled from a sample |
| `ARGUS_COMPOSITE_FKS` | `0` | Also infer foreign keys onto multi-column keys |
| `ARGUS_WEIGHT_INCLUSION` / `_NAME` / `_UNIQUENESS` / `_TYPE` | `0.45` / `0.42` / `0.08` / `0.05` | Confidence weights |
| `ARGUS_DENSE_DENSITY` / `ARGUS_DENSE_FACTOR` | `0.85` / `0.5` | Coincidence discount for dense integer parents |
| `ARGUS_SEMIDENSE_DENSITY` / `ARGUS_SEMIDENSE_FACTOR` | `0.5` / `0.75` | Milder discount for semi-dense parents |
| `ARGUS_PENALTY_*` | see `.env.example` | Surrogate-key, tiny-domain, sampled, and self-reference penalties |
| `ARGUS_MAX_CORRECTION_ATTEMPTS` | `3` | Self-correction budget per question |
| `ARGUS_QUERY_TIMEOUT` | `30` | Wall-clock seconds per query |

Raising `ARGUS_MIN_FK_CONFIDENCE` trades recall for precision; on a database with
unconventional naming, lowering it toward `0.5` recovers more relationships at
the cost of some false ones. The UI shows confidence on every edge either way.

---

## Known limitations

- **Composite foreign keys** are discovered one column at a time by default. Set
  `ARGUS_COMPOSITE_FKS=1` to also infer references to multi-column keys as a unit
  (`takes(course_id, sec_id, semester, year) → section`). On Spider it recovers 21
  more relationships but adds 16 false ones, and on BIRD it adds 3 false ones
  (formula_1's `pitStops → lapTimes`, a real but undeclared inclusion), so it is
  off until it can be tuned on a held-out split.
- **Orientation** cannot always be recovered from values alone. When both columns
  are unique, naming decides; where naming is silent, the direction is a guess,
  which is why discovery is scored undirected by default.
- **Very wide tables** (hundreds of columns) generate a large candidate space.
  The name filter keeps this tractable, but a database with no naming convention
  at all and hundreds of integer columns will be slow.
- **Schema-RAG is lexical (BM25 + graph), not semantic.** The FAISS vector layer
  on top of it uses hashed tokens, not a learned embedding, so it does not match
  synonyms (see "Schema-RAG retrieval" above).
- **PostgreSQL introspection covers one schema**: the connection's current
  schema, which follows `search_path` (`public` unless the URL sets
  `?options=-csearch_path=<schema>`).
- **Exploration cost.** Reproducible sampling reads and sorts every distinct
  value of a column that does not fit in the sample, where scan-order sampling
  could stop early. On the BIRD dev databases exploration takes about 10% longer
  (57 s → 63 s for all eleven); on a 1.8 GB PostgreSQL database with 372 tables
  it took about 3× longer (129 s → 420 s). It runs once per database, since the
  result is kept in memory.

---

## Team

Abraham Thomas Edakkara (U2303014) · Amrith Saras (U2303035) ·
Annabel Marianne Victor (U2303050) · Ayyappadas S (U2303067)

Guide: Mr. Sebin Jose

## References

- AutoGen — https://arxiv.org/abs/2308.08155
- Survey of Text-to-SQL in the Era of LLMs (Liu et al.) — https://arxiv.org/abs/2408.05109
- MAC-SQL — https://arxiv.org/abs/2312.11242
- Self-Correction Survey (Pan et al.) — https://arxiv.org/abs/2308.03188
