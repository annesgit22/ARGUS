"""Canonical value normalisation, shared by every place values are compared.

Relationship inference compares child and parent values in two places: in
memory, when the parent column fits in a sample, and inside the database,
when it does not. Both must apply the *same* normalisation, or a pair can
pass on one path and fail on the other. :func:`normalize_value` is the
definition; :func:`sql_normalize` renders an equivalent SQL expression for
the in-database path (on SQLite it calls :func:`normalize_value` itself,
registered as a SQL function by :mod:`argus.db`).
"""

from __future__ import annotations

import hashlib
from decimal import Decimal, InvalidOperation
from typing import Any

#: Name under which :func:`normalize_value` is registered on SQLite connections.
SQLITE_NORMALIZE_FUNCTION = "argus_norm"
#: Name under which :func:`sample_key` is registered on SQLite connections.
SQLITE_SAMPLE_KEY_FUNCTION = "argus_sample_key"

# Numbers whose decimal exponent exceeds this are treated as text: converting
# "1e999999" to an exact integer string would be absurdly expensive, and no
# key column holds such values.
_MAX_EXPONENT = 100

# A text value PostgreSQL treats as a number: the same shape Decimal accepts
# for plain decimal and scientific notation.
_PG_NUMERIC_PATTERN = r"^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+)?$"


def normalize_value(value: Any) -> str | None:
    """Canonicalise a cell so values compare across storage types.

    ``1``, ``1.0``, ``"1"``, and ``"007"`` all normalise to ``"1"``/``"7"``;
    other text is stripped and casefolded; blobs and empty strings normalise
    to ``None`` so they never contribute to an overlap.

    Integral numbers -- including numeric text and ``Decimal`` values -- are
    rendered exactly, so two long numeric codes (18-digit account numbers,
    say) never collapse into the same rounded float.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(round(value, 10))
    if isinstance(value, Decimal):
        return _normalize_decimal(value, None)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return None

    text_value = str(value).strip()
    if not text_value:
        return None

    # Text that is really a number normalises to the numeric form, so that
    # "007" in one table matches 7 in another.
    try:
        number = Decimal(text_value)
    except (InvalidOperation, ValueError):
        return text_value.casefold()
    return _normalize_decimal(number, text_value)


def _normalize_decimal(number: Decimal, text_value: str | None) -> str | None:
    """Exact rendering for integral values, rounded float form otherwise."""
    if not number.is_finite() or abs(number.adjusted()) > _MAX_EXPONENT:
        # "NaN", "Infinity", "1e999999": not identifiers -- compare as text.
        return text_value.casefold() if text_value is not None else str(number).casefold()
    if number == number.to_integral_value():
        return str(int(number))
    return repr(round(float(number), 10))


def is_canonical(value: Any) -> bool:
    """True when ``value`` already *is* its normalised form.

    For such values, comparing raw values (or their text, across types) gives
    the same answer as comparing normalised ones -- which is what lets the
    in-database inclusion check skip normalising a parent column.
    """
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, str) and normalize_value(value) == value


def sql_noncanonical(expression: str, family: str, dialect: str) -> str | None:
    """SQL counting the non-null values that may not be canonical.

    The test is a sufficient condition for :func:`is_canonical` evaluated in
    plain SQL: integers, and text that is a plain unsigned integer or that
    is printable ASCII, cannot be read as a number, and is already trimmed
    and lower-case. A count of zero therefore proves the whole column is
    canonical; anything else merely fails to prove it. ``None`` where the
    dialect has no equivalent.
    """
    if family == "blob":
        return None
    if dialect == "sqlite":
        x = expression
        canonical = (
            f"typeof({x}) = 'integer' OR (typeof({x}) = 'text' AND ("
            f"({x} GLOB '[1-9]*' AND NOT {x} GLOB '*[^0-9]*') OR {x} = '0' OR ("
            f"NOT {x} GLOB '*[^ -~]*' AND {x} GLOB '*[^0-9.eE+_ -]*' "
            f"AND {x} = lower(trim({x}, ' ')))))"
        )
    elif dialect.startswith("postgres"):
        if family == "integer":
            return "0"
        if family != "text":
            # Numbers, dates, and the rest render differently from their
            # normalised form often enough that proving otherwise is moot.
            return f"COUNT({expression})"
        t = f"CAST({expression} AS TEXT)"
        canonical = (
            f"{t} ~ '^(0|[1-9][0-9]*)$' OR ({t} !~ '^[0-9.eE+_ -]*$' "
            f"AND {t} ~ '^[ -~]*$' AND {t} = lower(btrim({t}, ' ')))"
        )
    else:
        return None
    return (
        f"SUM(CASE WHEN {expression} IS NOT NULL AND NOT ({canonical}) "
        f"THEN 1 ELSE 0 END)"
    )


def sample_key(value: Any) -> str | None:
    """A pseudo-random but fixed sort key for one value: the MD5 of its text.

    Sampling "the first n distinct values" in scan order depends on physical
    layout and, on PostgreSQL, on parallel and synchronized scans; sampling
    the *lowest* n values is deterministic but biased -- low values fall
    inside every dense integer key range by coincidence. Ordering by a hash
    of the value is both deterministic and unbiased. It matches PostgreSQL's
    ``md5(CAST(v AS TEXT))`` for integers and text.
    """
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
    else:
        data = str(value).encode("utf-8", errors="replace")
    return hashlib.md5(data).hexdigest()


def sql_sample_key(expression: str, dialect: str) -> str | None:
    """SQL for :func:`sample_key`, or ``None`` where no equivalent exists."""
    if dialect == "sqlite":
        return f"{SQLITE_SAMPLE_KEY_FUNCTION}({expression})"
    if dialect.startswith("postgres"):
        return f"md5(CAST({expression} AS TEXT))"
    return None


def sql_normalize(expression: str, family: str, dialect: str) -> str | None:
    """A SQL expression that normalises ``expression`` like :func:`normalize_value`.

    ``family`` is the column's coarse type family (see
    ``explorer.type_family``). Returns ``None`` for dialects without an
    equivalent, in which case callers fall back to comparing raw values.

    * SQLite calls :func:`normalize_value` directly through the
      ``argus_norm`` function :mod:`argus.db` registers on every connection,
      so the two paths agree exactly.
    * PostgreSQL gets an equivalent expression: integers as text, other
      numbers with trailing zeros removed, numeric-looking text parsed as a
      number, and all other text trimmed and lower-cased. Both sides of a
      comparison use the same expression, so it is internally consistent.
      It agrees with the Python rendering on ASCII text and on numbers; it
      can differ where PostgreSQL has no equivalent -- non-ASCII case
      folding (``lower()`` follows the database's locale and does not map
      "ß" to "ss"), non-ASCII whitespace, digit-group underscores
      ("1_000"), and non-integral numbers beyond ten decimal places --
      none of which occur in key columns in practice.
    """
    if dialect == "sqlite":
        # Calling back into Python for every row of a large parent is slow,
        # so only values whose normalisation needs Python get the callback.
        # Integers render as their text. Printable-ASCII text containing a
        # character no finite number can contain is never parsed as one, and
        # for ASCII, strip().casefold() is exactly trim().lower(). Everything
        # else -- number-shaped or non-ASCII text, reals, blobs -- goes
        # through normalize_value itself.
        call = f"{SQLITE_NORMALIZE_FUNCTION}({expression})"
        return (
            f"(CASE typeof({expression}) "
            f"WHEN 'null' THEN NULL "
            f"WHEN 'integer' THEN CAST({expression} AS TEXT) "
            f"WHEN 'text' THEN CASE WHEN {expression} GLOB '*[^ -~]*' "
            f"OR NOT {expression} GLOB '*[^0-9.eE+_ -]*' THEN {call} "
            f"ELSE lower(trim({expression}, ' ')) END "
            f"ELSE {call} END)"
        )
    if not dialect.startswith("postgres"):
        return None
    if family == "integer":
        return f"CAST({expression} AS TEXT)"
    if family == "real":
        return f"CAST(trim_scale(CAST({expression} AS NUMERIC)) AS TEXT)"
    trimmed = f"NULLIF(btrim(CAST({expression} AS TEXT), E' \\t\\n\\r\\f\\v'), '')"
    return (
        f"(CASE WHEN {trimmed} ~ '{_PG_NUMERIC_PATTERN}' "
        f"THEN CAST(trim_scale(CAST({trimmed} AS NUMERIC)) AS TEXT) "
        f"ELSE lower({trimmed}) END)"
    )
