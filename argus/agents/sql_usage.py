"""What a SQL statement actually relied on: its tables and its join predicates.

The learning loop confirms or refutes beliefs after a query runs. Crediting
every relationship between every table the query touched would confirm
edges the query never used -- a query that reads ``orders`` and
``customers`` through the right key would also "confirm" a spurious edge
between them. So the statement is parsed, and only the column pairs it
actually equates are reported:

* equality predicates anywhere -- ``ON a.x = b.y``, ``WHERE a.x = b.y``,
  including correlated subqueries;
* semi-joins written as ``a.x IN (SELECT b.y FROM ...)``;
* ``JOIN ... USING (col)``.

Aliases are resolved per scope (with outer scopes visible to correlated
subqueries). An unqualified column is resolved when exactly one table in
its scope has a column of that name. A qualified column of a derived table
or CTE is traced back to its base table when the derived query passes it
through unchanged; a pair that cannot be resolved is simply not reported,
which errs on the side of confirming less.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import sqlglot
from sqlglot import expressions as exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from ..db import sqlglot_dialect

ColumnRef = tuple[str, str]  # (lower-case table, lower-case column)


@dataclass
class SqlUsage:
    """Tables a statement reads, and the column pairs it joins on."""

    parsed: bool = False
    tables: set[str] = field(default_factory=set)
    join_pairs: set[frozenset[ColumnRef]] = field(default_factory=set)

    def joins(self, a: ColumnRef, b: ColumnRef) -> bool:
        return frozenset({a, b}) in self.join_pairs


def analyse_sql(sql: str, dialect: str, schema: dict[str, set[str]]) -> SqlUsage:
    """Parse ``sql`` and report its tables and join pairs.

    ``schema`` maps lower-case table names to their lower-case column names;
    it is used to resolve unqualified columns. Never raises: a statement
    that cannot be parsed yields ``SqlUsage(parsed=False)``.
    """
    usage = SqlUsage()
    if not sql or not sql.strip():
        return usage
    try:
        tree = sqlglot.parse_one(sql, read=sqlglot_dialect(dialect))
        scopes = list(traverse_scope(tree))
    except Exception:
        return usage
    usage.parsed = True

    by_expression = {id(scope.expression): scope for scope in scopes}
    for scope in scopes:
        for source in scope.sources.values():
            if isinstance(source, exp.Table) and source.name:
                usage.tables.add(source.name.lower())

        for eq in scope.find_all(exp.EQ):
            left = _resolve(_unwrap(eq.this), scope, schema)
            right = _resolve(_unwrap(eq.expression), scope, schema)
            _add(usage, left, right)

        for in_node in scope.find_all(exp.In):
            query = in_node.args.get("query")
            if query is None:
                continue
            inner = query.this if isinstance(query, exp.Subquery) else query
            inner_scope = by_expression.get(id(inner))
            selects = getattr(inner, "expressions", None) or []
            if inner_scope is None or len(selects) != 1:
                continue
            left = _resolve(_unwrap(in_node.this), scope, schema)
            right = _resolve(_unwrap(selects[0]), inner_scope, schema)
            _add(usage, left, right)

        _using_pairs(scope, schema, usage)
    return usage


def _add(usage: SqlUsage, left: ColumnRef | None, right: ColumnRef | None) -> None:
    if left is not None and right is not None and left != right:
        usage.join_pairs.add(frozenset({left, right}))


def _unwrap(node: exp.Expression | None) -> exp.Expression | None:
    """Look through parentheses, casts, and aliases to the column underneath."""
    while isinstance(node, (exp.Paren, exp.Cast, exp.TryCast, exp.Alias)):
        node = node.this
    return node


def _table_sources(scope: Scope) -> dict[str, str]:
    """Alias (lower) -> base table name (lower), for this scope only."""
    return {
        alias.lower(): source.name.lower()
        for alias, source in scope.sources.items()
        if isinstance(source, exp.Table) and source.name
    }


_MAX_DERIVED_DEPTH = 5


def _trace_derived(
    source: object, column: str, schema: dict[str, set[str]], depth: int
) -> ColumnRef | None:
    """The base column a derived table or CTE exposes as ``column``.

    Only a plain pass-through is traced (``SELECT customer_id``, ``SELECT
    o.customer_id AS cid``, or ``SELECT *``); a computed column, a UNION or
    an aggregate yields ``None``, which errs on the side of confirming less.
    """
    if not isinstance(source, Scope) or depth >= _MAX_DERIVED_DEPTH:
        return None
    select = source.expression
    if not isinstance(select, exp.Select):
        return None
    for projection in select.expressions:
        if isinstance(projection, exp.Star):
            return _resolve(exp.column(column), source, schema, depth + 1)
        if projection.alias_or_name.lower() == column:
            return _resolve(_unwrap(projection), source, schema, depth + 1)
    return None


def _resolve(
    node: exp.Expression | None,
    scope: Scope,
    schema: dict[str, set[str]],
    depth: int = 0,
) -> ColumnRef | None:
    if not isinstance(node, exp.Column) or not node.name:
        return None
    column = node.name.lower()
    qualifier = node.table.lower() if node.table else ""

    current: Scope | None = scope
    while current is not None:
        tables = _table_sources(current)
        if qualifier:
            if qualifier in tables:
                return tables[qualifier], column
            sources = {a.lower(): s for a, s in current.sources.items()}
            if qualifier in sources:
                # A derived table or CTE: follow the column into its SELECT.
                return _trace_derived(sources[qualifier], column, schema, depth)
        else:
            owners = {t for t in tables.values() if column in schema.get(t, set())}
            if len(owners) == 1:
                return owners.pop(), column
            if len(owners) > 1:
                return None  # ambiguous
            if not tables and len(current.sources) == 1:
                # The scope reads a single derived table or CTE.
                (source,) = current.sources.values()
                traced = _trace_derived(source, column, schema, depth)
                if traced is not None:
                    return traced
        current = current.parent
    return None


def _using_pairs(scope: Scope, schema: dict[str, set[str]], usage: SqlUsage) -> None:
    select = scope.expression
    if not isinstance(select, exp.Select):
        return
    tables = _table_sources(scope)
    for join in select.args.get("joins") or []:
        using = join.args.get("using") or []
        if not using or not isinstance(join.this, exp.Table):
            continue
        right_alias = (join.this.alias_or_name or "").lower()
        right = tables.get(right_alias)
        if right is None:
            continue
        for ident in using:
            column = (getattr(ident, "name", "") or "").lower()
            if not column:
                continue
            for alias, table in tables.items():
                if alias != right_alias and column in schema.get(table, set()):
                    _add(usage, (table, column), (right, column))


# ------------------------------------------------------------ error parsing

_MISSING_COLUMN = (
    re.compile(r"no such column:\s*([\w.\"`\[\]]+)", re.IGNORECASE),            # SQLite
    re.compile(r"column\s+\"?([\w.\"]+?)\"?\s+does not exist", re.IGNORECASE),  # PostgreSQL
    re.compile(r"unknown column\s+'([^']+)'", re.IGNORECASE),                   # MySQL
)
_MISSING_TABLE = (
    re.compile(r"no such table:\s*([\w.\"`\[\]]+)", re.IGNORECASE),             # SQLite
    re.compile(r"relation\s+\"?([\w.\"]+?)\"?\s+does not exist", re.IGNORECASE),
    re.compile(r"table\s+'([^']+)'\s+doesn't exist", re.IGNORECASE),           # MySQL
)


def missing_identifier(error: str | None) -> tuple[str | None, str | None]:
    """``(column, table)`` named as missing by a database error, lower-case.

    Qualifiers are stripped: ``no such column: T1.cust_id`` gives
    ``("cust_id", None)``; ``no such table: main.foo`` gives ``(None, "foo")``.
    """
    if not error:
        return None, None

    def last_part(raw: str) -> str:
        return raw.replace('"', "").replace("`", "").replace("[", "").replace("]", "").split(".")[-1].lower()

    for pattern in _MISSING_COLUMN:
        match = pattern.search(error)
        if match:
            return last_part(match.group(1)), None
    for pattern in _MISSING_TABLE:
        match = pattern.search(error)
        if match:
            return None, last_part(match.group(1))
    return None, None
