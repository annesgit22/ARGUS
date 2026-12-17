"""Deterministic identifier analysis.

Column and table names carry most of the signal about how a schema fits
together. These helpers turn identifiers into comparable token sets and score
how strongly a child column's name suggests it references a given parent.
Everything here is pure and side-effect free, so it is directly unit-testable.
"""

from __future__ import annotations

import re
from functools import lru_cache

# Tokens that appear in almost every identifier and therefore carry no
# discriminating information when comparing two names.
STOPWORD_TOKENS = frozenset({"tbl", "table", "the", "of", "data", "info", "record"})

# Tokens that mark a column as an identifier rather than a value.
KEY_TOKENS = frozenset({"id", "code", "key", "no", "num", "number", "ref", "fk", "pk"})

# Tokens that name a self-reference: a row pointing at another row of the same
# table (employees.manager_id -> employees.employee_id).
HIERARCHY_TOKENS = frozenset(
    {
        "manager", "parent", "supervisor", "boss", "owner", "predecessor",
        "successor", "sponsor", "mentor", "head", "lead", "referrer",
        "referred", "reports", "previous", "prior", "next", "replaces",
        "replaced", "origin", "root", "master",
    }
)

# Linking words allowed in a bare role name such as ReportsTo or SupervisedBy.
_LINK_TOKENS = frozenset({"to", "by", "for", "of", "under"})


def _is_own_key(table_name: str, column_name: str) -> bool:
    """True when a column is its table's own id: employees.EmployeeId, employees.id."""
    tokens = normalize_tokens(column_name)
    if tokens == ("id",):
        return True
    if tokens and tokens[-1] in KEY_TOKENS:
        tokens = tokens[:-1]
    return bool(tokens) and tokens == normalize_tokens(table_name)


_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")
_TRAILING_DIGITS = re.compile(r"(?<=[A-Za-z])(\d+)$")


@lru_cache(maxsize=8192)
def tokenize(identifier: str) -> tuple[str, ...]:
    """Split an identifier into lowercase word tokens.

    Handles ``snake_case``, ``camelCase``, ``PascalCase``, ``kebab-case``,
    spaces, and trailing digits::

        >>> tokenize("customerID")
        ('customer', 'id')
        >>> tokenize("SINGER_IN_CONCERT")
        ('singer', 'in', 'concert')
    """
    if not identifier:
        return ()
    spaced = _CAMEL_BOUNDARY.sub(" ", identifier)
    spaced = _NON_ALNUM.sub(" ", spaced)
    tokens: list[str] = []
    for raw in spaced.split():
        raw = _TRAILING_DIGITS.sub(r" \1", raw).strip()
        for part in raw.split():
            token = part.lower()
            if token and token not in STOPWORD_TOKENS:
                tokens.append(token)
    return tuple(tokens)


@lru_cache(maxsize=8192)
def singularize(word: str) -> str:
    """A small, conservative English singulariser.

    It only strips endings that are unambiguous, because over-eager
    singularisation ("address" -> "addres") creates false name matches.
    """
    lowered = word.lower()
    if len(lowered) <= 3:
        return lowered

    irregular = {
        "people": "person",
        "children": "child",
        "men": "man",
        "women": "woman",
        "teeth": "tooth",
        "feet": "foot",
        "mice": "mouse",
        "geese": "goose",
        "data": "datum",
        "indices": "index",
        "matrices": "matrix",
        "vertices": "vertex",
    }
    if lowered in irregular:
        return irregular[lowered]

    # Words that end in -ss, -us, -is are already singular.
    if lowered.endswith(("ss", "us", "is", "sis")):
        return lowered

    if lowered.endswith("ies") and len(lowered) > 4:
        return lowered[:-3] + "y"
    if lowered.endswith(("ches", "shes", "sses", "xes", "zes")):
        return lowered[:-2]
    if lowered.endswith("ves") and len(lowered) > 4:
        return lowered[:-3] + "f"
    if lowered.endswith("s") and not lowered.endswith("ss"):
        return lowered[:-1]
    return lowered


def normalize_tokens(identifier: str) -> tuple[str, ...]:
    """Tokenise and singularise, so ``customers`` matches ``customer``."""
    return tuple(singularize(t) for t in tokenize(identifier))


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _embedded(words: frozenset[str], names: frozenset[str]) -> bool:
    """True when a word of at least four letters sits inside one of ``names``
    (``hero`` in ``superhero``), or one of them inside it."""
    return any(
        len(min(w, n, key=len)) >= 4 and (w in n or n in w)
        for w in words
        for n in names
    )


def is_key_like(column_name: str) -> bool:
    """True when a column name looks like an identifier (``*_id``, ``code``)."""
    tokens = normalize_tokens(column_name)
    return bool(tokens) and tokens[-1] in KEY_TOKENS


def name_similarity(
    child_table: str,
    child_column: str,
    parent_table: str,
    parent_column: str,
) -> float:
    """Score in ``[0, 1]`` for how strongly a name suggests a foreign key.

    The scale is deliberately coarse and rule-ordered rather than learned, so
    that every score can be explained to a user in one sentence.
    """
    child_col_t = normalize_tokens(child_column)
    parent_col_t = normalize_tokens(parent_column)
    parent_tbl_t = normalize_tokens(parent_table)
    child_tbl_t = normalize_tokens(child_table)

    if not child_col_t or not parent_col_t:
        return 0.0

    child_col_set = frozenset(child_col_t)
    parent_col_set = frozenset(parent_col_t)
    parent_tbl_set = frozenset(parent_tbl_t)

    # "Distinguishing" tokens are what is left after stripping the generic key
    # words. They are what actually says *which* thing is being referenced:
    # in ``manager_id`` the signal is "manager", not "id".
    child_distinct = child_col_set - KEY_TOKENS
    parent_reference = (parent_col_set | parent_tbl_set) - KEY_TOKENS

    # The strongest signal: the child column spells out the parent table and
    # the parent column, e.g. orders.customer_id -> customers.id
    if parent_tbl_set and parent_tbl_set <= child_col_set and parent_col_set <= child_col_set:
        return 1.0

    # Identical names, e.g. frpm.CDSCode -> schools.CDSCode. Only meaningful
    # when the name is key-like -- two tables both having a "name" column says
    # nothing about a reference -- and only strong when the shared name carries
    # a distinguishing token. Two tables that both call their key "id" tell us
    # nothing at all.
    if child_col_t == parent_col_t:
        if not is_key_like(child_column):
            return 0.35
        if not child_distinct:
            return 0.30
        return 1.0 if (child_distinct & parent_reference) else 0.6

    # A self-reference named by a hierarchy word: employees.manager_id
    # pointing back at employees.employee_id.
    if (
        child_table.lower() == parent_table.lower()
        and (child_distinct & HIERARCHY_TOKENS)
        and is_key_like(parent_column)
        and (
            is_key_like(child_column)
            or (
                # A bare role name (ReportsTo, manager, parent): only the
                # hierarchy word plus a linking word, pointing at the table's
                # own id. Value columns such as prior_visits do not qualify.
                not (child_distinct - HIERARCHY_TOKENS - _LINK_TOKENS)
                and _is_own_key(child_table, parent_column)
            )
        )
    ):
        return 0.9

    # The child column names the parent table and ends in a key token,
    # e.g. concert.stadium_id -> stadium.id
    if parent_tbl_set and parent_tbl_set <= child_col_set and child_col_t[-1] in KEY_TOKENS:
        return 0.95

    # The child column is exactly the parent table name, e.g. film.director
    # -> director.name, or a lookup column holding a code.
    if parent_tbl_t and child_col_t == parent_tbl_t:
        return 0.85

    # The same, behind an explicit "link to" prefix: BIRD's student_club
    # attendance.link_to_event -> event.event_id.
    if parent_tbl_t and child_col_t[:2] == ("link", "to") and child_col_t[2:] == parent_tbl_t:
        return 0.85

    # A numbered slot naming the parent table, pointing at its key: BIRD's
    # european_football_2 Match.home_player_1 .. away_player_11 ->
    # Player.player_api_id. The table name must sit right before the number,
    # which leaves out the slots' coordinate columns (home_player_X1): small
    # integers that a dense 1..n key would otherwise contain by accident.
    if (
        parent_tbl_t
        and len(child_col_t) >= 2
        and child_col_t[-1].isdigit()
        and child_col_t[-2] == parent_tbl_t[-1]
        and parent_tbl_set <= child_col_set
        and is_key_like(parent_column)
    ):
        return 0.8

    # The child column ends with the parent column, e.g. billing_country_code
    # -> country.code, and shares a token with the parent table.
    if (
        len(child_col_t) > len(parent_col_t)
        and child_col_t[-len(parent_col_t) :] == parent_col_t
        and (parent_tbl_set & child_col_set)
    ):
        return 0.8

    # Same suffix but no table-name agreement: weak but non-zero. A suffix
    # made only of key words (``id``, ``code``) says nothing -- every
    # ``*_id`` column shares it -- so ``student_id -> marks.id`` falls through
    # to the key-to-key rule below, which asks whether the names agree at all.
    # A word inside the table name still counts as agreement:
    # ``hero_id -> superhero.id``.
    if (
        len(child_col_t) > len(parent_col_t)
        and child_col_t[-len(parent_col_t) :] == parent_col_t
        and ((parent_col_set - KEY_TOKENS) or _embedded(child_distinct, parent_tbl_set))
    ):
        return 0.55

    # Two key-like columns. The verdict turns entirely on whether the child's
    # distinguishing token names the parent at all. ``manager_id`` and
    # ``customer_id`` are both keys, but nothing connects them -- and integer
    # keys overlap by coincidence all the time, so a permissive score here is
    # what produces false relationships.
    overlap = _jaccard(child_col_set, parent_col_set | parent_tbl_set)
    if is_key_like(child_column) and is_key_like(parent_column):
        if not child_distinct:
            return 0.30
        if child_distinct & parent_reference:
            return min(0.75, 0.4 + _jaccard(child_distinct, parent_reference) * 0.5)
        return 0.15

    # Discount matches where the child column looks like it belongs to its own
    # table rather than pointing elsewhere (customers.customer_name).
    if frozenset(child_tbl_t) <= child_col_set and not (parent_tbl_set & child_col_set):
        return overlap * 0.3

    return overlap * 0.5


def describe_name_evidence(
    child_table: str, child_column: str, parent_table: str, parent_column: str
) -> str:
    """A short human-readable justification for the name score."""
    score = name_similarity(child_table, child_column, parent_table, parent_column)
    if score >= 0.95:
        return (
            f"'{child_column}' names both the '{parent_table}' table and its "
            f"'{parent_column}' column"
        )
    if score >= 0.8:
        return f"'{child_column}' matches the '{parent_table}' table name"
    if score >= 0.5:
        return f"'{child_column}' shares its suffix with '{parent_column}'"
    if score > 0:
        return "weak token overlap between the column names"
    return "no naming signal"


# Identifiers reach the rules singularised ("reports" -> "report"), so the
# hierarchy words must match in both forms.
HIERARCHY_TOKENS = HIERARCHY_TOKENS | frozenset(singularize(t) for t in HIERARCHY_TOKENS)
