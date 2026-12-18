"""SQL generation and self-correction.

The generator turns a natural-language question plus a retrieved schema
context into SQL, then hands it to the validator, which executes it and --
when it fails -- feeds the database's own error message back to the model for
a bounded number of repair attempts.

Two design choices are worth noting:

* The prompt carries the *confidence* of each inferred relationship, not just
  its existence. The model is told to prefer high-confidence joins and to say
  so when it has to rely on a speculative one.
* The reasoning trace is requested as structured JSON alongside the SQL, so
  the explainability panel in the UI is populated by the same call that
  produces the query rather than by a second round-trip.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from ..config import Settings, get_settings
from ..db import Database, QueryResult, UnsafeQueryError, assert_read_only
from ..models import RetrievedContext
from .llm import LLMClient, LLMResponse, LLMUnavailableError, extract_json
from .retriever import SchemaRetriever

log = logging.getLogger("argus.generator")

SYSTEM_PROMPT = """\
You are the SQL generation agent inside ARGUS, a system that explores \
undocumented databases and answers questions about them.

You will be given a slice of a database schema that was discovered \
automatically. Some relationships are DECLARED (read from the catalog and \
certain); others are INFERRED with a confidence score between 0 and 1, derived \
from value overlap and naming evidence. Prefer declared and high-confidence \
relationships. If you must rely on a relationship below 0.75 confidence, say so \
in your reasoning.

Rules you must follow:
- Emit exactly ONE SELECT statement. Never INSERT, UPDATE, DELETE, CREATE, \
DROP, ALTER, ATTACH, or PRAGMA.
- Use only the tables and columns given to you. Do not invent names.
- Write SQL for the {dialect} dialect.
- Quote identifiers that contain spaces or reserved words.
- When the question implies a filter on a text value, match the casing shown in \
the example values.
- Default to INNER JOIN unless the question implies rows with no match should \
still appear (words like "all", "including those with none", "even if").
- If a column in the schema already represents the exact value being asked for, \
select it directly rather than recomputing an equivalent expression yourself.
- Return exactly the columns the question asks for, and nothing else. Do not \
add helper columns such as the count or score used to rank or filter: for \
"which X has the most Y", select only X.

Respond with a single JSON object and nothing else:
{{
  "sql": "the SELECT statement, on one or more lines",
  "reasoning": "why this query answers the question, 1-3 sentences",
  "tables_used": ["table names you referenced"],
  "join_path": "human-readable join chain, or empty string if no join",
  "assumptions": ["anything you had to assume, may be empty"],
  "confidence": 0.0
}}
"""

USER_TEMPLATE = """\
DATABASE: {database_id} ({dialect})

SCHEMA
------
{schema}

QUESTION
--------
{question}
{extra}"""

REPAIR_TEMPLATE = """\
The SQL you produced failed.

SQL
---
{sql}

ERROR ({error_type})
-----
{error}

{hint}
Produce a corrected query in the same JSON format. If the error indicates a \
column or table does not exist, re-read the schema above and pick a name that \
does.
"""


@dataclass
class GenerationAttempt:
    """One pass through generate -> validate."""

    attempt: int
    sql: str
    reasoning: str = ""
    assumptions: list[str] = field(default_factory=list)
    tables_used: list[str] = field(default_factory=list)
    join_path: str = ""
    model_confidence: float = 0.0
    result: QueryResult | None = None
    error: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        return self.result is not None and self.result.ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "attempt": self.attempt,
            "sql": self.sql,
            "reasoning": self.reasoning,
            "assumptions": self.assumptions,
            "tables_used": self.tables_used,
            "join_path": self.join_path,
            "model_confidence": round(self.model_confidence, 4),
            "succeeded": self.succeeded,
            "error": self.error,
            "usage": self.usage,
            "result": self.result.to_dict() if self.result else None,
        }


class SQLGenerator:
    """Generates SQL from a retrieved context, with a self-correction loop."""

    def __init__(
        self,
        database: Database,
        retriever: SchemaRetriever,
        llm: LLMClient,
        settings: Settings | None = None,
    ) -> None:
        self.db = database
        self.retriever = retriever
        self.llm = llm
        self.settings = settings or get_settings()

    # ------------------------------------------------------------------ main

    def generate(
        self, question: str, context: RetrievedContext, *, hint: str = ""
    ) -> list[GenerationAttempt]:
        """Generate and repair until the query runs or attempts are exhausted."""
        if not getattr(self.llm, "available", False):
            raise LLMUnavailableError(
                "SQL generation needs a configured LLM. Set DEEPSEEK_API_KEY."
            )

        schema_text = self.retriever.render_schema(context)
        system = SYSTEM_PROMPT.format(dialect=self.db.dialect)
        extra = f"\nHINT\n----\n{hint}\n" if hint else ""
        user = USER_TEMPLATE.format(
            database_id=self.db.database_id,
            dialect=self.db.dialect,
            schema=schema_text,
            question=question,
            extra=extra,
        )

        attempts: list[GenerationAttempt] = []
        max_attempts = max(1, self.settings.max_correction_attempts)

        for index in range(1, max_attempts + 1):
            try:
                response = self.llm.complete(system, user, json_mode=True)
            except LLMUnavailableError:
                raise
            except Exception as err:  # defensive: never crash the pipeline
                log.exception("LLM call failed")
                attempts.append(
                    GenerationAttempt(attempt=index, sql="", error=f"LLM error: {err}")
                )
                break

            attempt = self._parse(index, response)
            if attempt.sql:
                attempt.result = self._execute(attempt.sql)
                if attempt.result is not None and not attempt.result.ok:
                    attempt.error = attempt.result.error
            attempts.append(attempt)

            if attempt.succeeded:
                break
            if index == max_attempts:
                break

            user = (
                user
                + "\n\n"
                + REPAIR_TEMPLATE.format(
                    sql=attempt.sql or "(no SQL was produced)",
                    error=attempt.error or "The model did not return a SQL statement.",
                    error_type=(attempt.result.error_type if attempt.result else "ParseError"),
                    hint=self._repair_hint(attempt, context),
                )
            )

        return attempts

    # ---------------------------------------------------------------- helpers

    @staticmethod
    def _parse(index: int, response: LLMResponse) -> GenerationAttempt:
        payload = extract_json(response.text)
        sql = str(payload.get("sql") or "").strip()
        attempt = GenerationAttempt(
            attempt=index,
            sql=sql,
            reasoning=str(payload.get("reasoning") or "").strip(),
            assumptions=[str(a) for a in (payload.get("assumptions") or [])],
            tables_used=[str(t) for t in (payload.get("tables_used") or [])],
            join_path=str(payload.get("join_path") or "").strip(),
            usage=response.to_dict(),
        )
        try:
            attempt.model_confidence = float(payload.get("confidence") or 0.0)
        except (TypeError, ValueError):
            attempt.model_confidence = 0.0

        if not sql:
            attempt.error = "The model did not return a SQL statement."
        return attempt

    def _execute(self, sql: str) -> QueryResult:
        try:
            assert_read_only(sql, self.db.dialect)
        except UnsafeQueryError as err:
            return QueryResult(sql=sql, error=str(err), error_type="UnsafeQueryError")
        return self.db.execute(
            sql,
            row_limit=self.settings.result_row_limit,
            timeout=self.settings.query_timeout,
        )

    def _repair_hint(self, attempt: GenerationAttempt, context: RetrievedContext) -> str:
        """Turn a database error into a targeted correction instruction."""
        message = (attempt.error or "").lower()
        available = ", ".join(t.name for t in context.tables)

        if "no such column" in message or "does not exist" in message or "unknown column" in message:
            columns = []
            for table in context.tables:
                columns.append(
                    f"{table.name}({', '.join(c.name for c in table.columns)})"
                )
            return (
                "A name you used does not exist. These are the only columns "
                "available:\n" + "\n".join(columns) + "\n"
            )
        if "no such table" in message or "relation" in message and "does not exist" in message:
            return f"Use only these tables: {available}.\n"
        if "ambiguous" in message:
            return "Qualify every column with its table alias to remove the ambiguity.\n"
        if "syntax" in message:
            return f"Check the syntax carefully against the {self.db.dialect} dialect.\n"
        if "time budget" in message or "timeout" in message:
            return (
                "The query was too slow. Reduce the work: avoid cross joins, "
                "add the missing join condition, and aggregate before joining "
                "where possible.\n"
            )
        if "group by" in message or "aggregate" in message:
            return (
                "Every non-aggregated column in the SELECT list must appear in "
                "the GROUP BY clause.\n"
            )
        return ""
