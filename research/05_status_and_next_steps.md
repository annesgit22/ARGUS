# ARGUS: where we are and what to do next (plain-language guide)

*Written 13 Dec 2026, after pulling your friend's latest changes.*

---

## A quick reminder: what ARGUS does

ARGUS is an assistant that answers questions about a database in plain English. It writes the database query (SQL) for you.

Many real databases are messy. They often don't record which tables are connected. For example, they might not say that "orders" links to "customers". ARGUS works out these hidden connections by itself. It does this by looking at the data. Then it remembers what it learned.

---

## Part 1: What has been fixed ✅

| Problem in the old version | What it meant | Status now |
|---|---|---|
| **Results changed every run** | Running ARGUS twice on the same database could give different answers. | ✅ **Fixed.** Same database, same result, every time. |
| **Misleading statistics from small samples** | ARGUS looked at only part of a big table, so its numbers could be wrong. Then it believed fake connections. | ✅ **Fixed.** It now checks the full table where it matters. |
| **Views mistaken for real tables** | Views are saved queries that copy data from other tables. ARGUS treated them as tables. The copied columns looked like perfect connections, so it found lots of fake ones. | ✅ **Fixed.** On the Northwind test database, wrong connections dropped from 38 to 1. |
| **Partitioned tables counted many times** (PostgreSQL) | One big table split into chunks was treated as dozens of separate tables. | ✅ **Fixed.** On the Pagila test database, wrong connections dropped from 226 to 5. |
| **Numbers and text compared differently in two places** | "007" and 7 matched in one part of the code but not in another. | ✅ **Fixed.** Both parts now agree. |
| **Too much credit for "the query ran"** | Any query that ran without crashing counted as proof that every connection in it was correct. | 🟡 **Partly fixed.** Now only the connections the query actually used get credit. But "it ran" still doesn't mean "the answer was right". |
| **Connections that use two or more columns** | Some tables connect through two columns together, such as (student_id, course_id). ARGUS couldn't find these at all. | 🟡 **Partly fixed.** ARGUS can now find them, but the feature is switched **off** by default. It also adds wrong connections, so it needs more work. |
| **The "smart search" layer** | It claimed to understand meaning (for example, that "client" means "customer"). It didn't. | 🟡 **Honest now.** The false claims were removed. Tests showed it found **zero** extra tables, so it is still useless. |
| **Finding the right tables for a question** | ARGUS sometimes missed a table that was two steps away. | ✅ **Improved.** It now finds all the needed tables for 98.8% of BIRD questions (was 96.4%) and 100% of Spider questions (was 99.6%). |

---

## Part 2: Problems that are still left ❌

These are things ARGUS still gets wrong or can't do.

1. **It doesn't notice when only the data changes.**
   If someone adds or edits rows but doesn't change the table structure, ARGUS doesn't notice. Our test caught **0 out of 74** such changes. Old saved answers can then be quietly wrong: up to **14.5%** of them in our test.

2. **Renaming a table breaks a lot.**
   One renamed table broke **48%** of saved queries. ARGUS throws them away instead of fixing them.

3. **It forgets too much when something changes.**
   When one column changes, ARGUS throws away everything about the whole table. That discards **3 to 6 times** more saved work than needed.

4. **It doesn't record what each answer depended on.**
   It records which tables an answer used. It doesn't record which columns or connections it used. So it can't tell you which past answers a change affects.

5. **SQLite databases are re-scanned from scratch after any change.**
   PostgreSQL databases only update the part that changed. SQLite should do the same.

6. **"The query ran" is still treated as "the answer is correct."**
   A query can run perfectly and still give the wrong answer.

7. **The "smart search" layer still adds nothing.**
   It should either use a real meaning-based search or be removed.

8. **Never tested end to end.**
   We have never measured how often ARGUS gives the **correct final answer** with an AI writing the SQL. One experiment (the BIRD drift test) also stopped after 3 of its 11 databases.

9. **Slower on very big databases.**
   One large database (musicbrainz) now takes 7 minutes to explore. It used to take 2.

---

## Part 3: New research ideas where Claude can help 💡

Each idea below is **not done yet** by other researchers, as far as our search found. Each one also uses **Claude** (an AI model) in a way that makes sense.

### Idea A: "Keep the AI's knowledge up to date" ⭐ *best idea*
**The problem:** ARGUS learns how tables connect and saves good answers. When the database changes, that saved knowledge can silently become wrong.

**The idea:** When the database changes, find *exactly* which learned facts and saved answers are affected. Re-check only those. Throw nothing else away.

**Where Claude helps:** When a table is renamed or split, Claude **rewrites the old saved queries** to match the new structure, instead of deleting them. Then ARGUS runs the old and new versions to check that they agree.

**Why it's new:** No published Text-to-SQL paper does this. Products like Vanna list it as an open problem. We already have numbers showing the problem is real: 48%, 14.5%, and 0 of 74.

### Idea B: "Know when to say I'm not sure"
**The problem:** ARGUS sometimes uses a connection it only *guessed*, then gives a confident-looking answer.

**The idea:** When an answer depends on a weak guess, Claude says so. It might say: *"I'm not confident. This answer assumes orders.cust_no links to customers.id, which I only guessed."* Or it can decline to answer.

**Why it's new:** Existing work only does this when the connections are officially recorded in the database, not when they are guessed.

### Idea C: "Did it run, or is it actually right?"
**The problem:** "The query didn't crash" is not the same as "the answer is correct".

**The idea:** Claude acts as a checker. It looks at the question, the query and the result. Then it asks: does this make sense? (Example: "total sales is negative, so something is wrong.") Only answers that pass this check teach ARGUS that a connection is true.

### Idea D: "Explain the answer so people can spot mistakes"
**The idea:** Claude writes a short, plain explanation of *why* it joined two tables. For example: "98% of order IDs appear in the customers table." Then we run a small study with real people. Do these explanations help them catch wrong answers?

### Idea E: A new test set (benchmark)
**The problem:** No public test set combines both of these:
- a database with **no documentation**
- a database that **changes over time** while people keep asking questions

**The idea:** Build one from Spider and BIRD. Hide the connection info and change the database step by step. Ask questions in between. Claude can help write realistic questions and plan realistic changes. Other researchers could then use this test set.

---

## Part 4: Suggested order of work

1. **Fix the quick bugs first:**
   - column-level forgetting (Part 2, #3)
   - recording what each answer used (#4)
   - SQLite incremental updates (#5)
2. **Run the missing experiments:**
   - finish the BIRD drift test (needs about 5 GB of free disk space)
   - get one end-to-end accuracy number with Claude writing the SQL
3. **Write up Idea A** and post it publicly (on arXiv) **soon**. Three similar papers came out between Sep and Nov 2026, so someone else could publish this first.
4. Build **Idea E** (the test set) alongside it, then add Ideas B, C and D.

---

### Words you might see

| Word | Meaning |
|---|---|
| **Foreign key (FK)** | A recorded link between two tables, like orders → customers. |
| **Join** | Combining two tables using that link. |
| **Drift** | The database changing over time (structure or data). |
| **Invalidation** | Marking saved knowledge as "might be wrong now". |
| **Benchmark** | A standard test set used to compare systems. |
| **Spider / BIRD** | Two well-known public benchmarks of database questions. |
| **Precision** | Of the connections ARGUS found, how many were real. |
| **Recall** | Of the real connections, how many ARGUS found. |
