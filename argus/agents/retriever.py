"""Schema-RAG retrieval.

Large schemas do not fit in a prompt. This agent picks the slice that a given
question actually needs, in two stages:

1. **Lexical scoring** (deterministic) -- BM25-style scoring of the question's
   tokens against each table's "document": its name, its column names, and a
   sample of its values. Cell values matter more than they look: a question
   about "France" only points at ``country`` because ``country.name`` contains
   that string.

2. **Graph expansion** (deterministic) -- the top-scoring tables are seeds, and
   the schema graph pulls in the tables needed to join them. A question about
   singers and concerts needs the bridge table between them even though the
   question never names it.

3. **Vector rescue** (deterministic) -- a FAISS index of hashed token vectors
   that may add tables the first two stages missed while there is room under
   ``max_tables``. It is lexical, not semantic; true synonym matching would
   need a learned embedding model.

Every stage is deterministic and works offline, which is what makes benchmark
runs reproducible.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

from ..models import (
    JoinPath,
    Relationship,
    RetrievedContext,
    SchemaSnapshot,
    TableProfile,
)
from .naming import normalize_tokens, tokenize
from .schema_graph import SchemaGraph
from .vector_index import VectorIndex

# BM25 parameters. k1 controls term-frequency saturation, b the length
# normalisation. These are the standard defaults and work well here because
# table "documents" vary a lot in length.
_K1 = 1.4
_B = 0.72

# Question words that should never drive table selection.
_QUESTION_STOPWORDS = frozenset(
    {
        "a", "an", "and", "any", "are", "as", "at", "be", "been", "by", "did",
        "do", "does", "each", "every", "for", "from", "give", "had", "has",
        "have", "how", "i", "in", "is", "it", "its", "list", "many", "me",
        "most", "much", "of", "on", "or", "please", "show", "some", "than",
        "that", "the", "their", "them", "there", "these", "they", "this",
        "those", "to", "was", "were", "what", "when", "where", "which", "who",
        "whom", "whose", "why", "will", "with", "return", "find", "tell",
        "count", "all", "s",
    }
)


@dataclass
class _TableDocument:
    table: str
    tokens: tuple[str, ...]
    name_tokens: frozenset[str]
    column_tokens: frozenset[str]
    value_tokens: frozenset[str]
    length: int


def question_tokens(question: str) -> list[str]:
    """Content-bearing tokens from a natural-language question."""
    return [t for t in normalize_tokens(question) if t not in _QUESTION_STOPWORDS and len(t) > 1]


class SchemaRetriever:
    """Selects the schema context for a question."""

    def __init__(self, snapshot: SchemaSnapshot, graph: SchemaGraph | None = None) -> None:
        self.snapshot = snapshot
        self.graph = graph or SchemaGraph(snapshot)
        self._documents: dict[str, _TableDocument] = {}
        self._doc_freq: Counter[str] = Counter()
        self._avg_length = 1.0
        self._vector_index = VectorIndex()
        self._index()

    # ----------------------------------------------------------------- index

    def _index(self) -> None:
        for table in self.snapshot.tables:
            tokens: list[str] = []
            name_tokens = set(normalize_tokens(table.name))
            tokens.extend(name_tokens)
            # The table name is the strongest signal, so it is weighted by
            # repetition rather than by a separate multiplier.
            tokens.extend(name_tokens)
            tokens.extend(name_tokens)

            column_tokens: set[str] = set()
            value_tokens: set[str] = set()
            for col in table.columns:
                col_tokens = set(normalize_tokens(col.name))
                column_tokens |= col_tokens
                tokens.extend(col_tokens)
                tokens.extend(col_tokens)

                # Only low-cardinality text columns contribute their values:
                # indexing every value of a free-text column would drown the
                # schema signal.
                if col.distinct_count and col.distinct_count <= 200:
                    for value in col.example_values:
                        vt = set(normalize_tokens(str(value)))
                        value_tokens |= vt
                        tokens.extend(vt)

            document = _TableDocument(
                table=table.name,
                tokens=tuple(tokens),
                name_tokens=frozenset(name_tokens),
                column_tokens=frozenset(column_tokens),
                value_tokens=frozenset(value_tokens),
                length=max(1, len(tokens)),
            )
            self._documents[table.name] = document
            for token in set(tokens):
                self._doc_freq[token] += 1

        if self._documents:
            self._avg_length = sum(d.length for d in self._documents.values()) / len(
                self._documents
            )

        # The vector layer indexes the same per-table token multiset as BM25,
        # just embedded (hashed) instead of scored lexically. It re-weights the
        # same lexical overlap; it cannot match synonyms (see vector_index.py).
        self._vector_index.build({name: doc.tokens for name, doc in self._documents.items()})

    # --------------------------------------------------------------- scoring

    def score_tables(self, question: str) -> dict[str, float]:
        """BM25 score per table, normalised so the best table scores 1.0."""
        terms = question_tokens(question)
        if not terms or not self._documents:
            return {name: 0.0 for name in self._documents}

        total_docs = len(self._documents)
        raw: dict[str, float] = {}

        for name, doc in self._documents.items():
            counts = Counter(doc.tokens)
            score = 0.0
            for term in terms:
                freq = counts.get(term, 0)
                if freq == 0:
                    continue
                doc_freq = self._doc_freq.get(term, 0)
                idf = math.log(1 + (total_docs - doc_freq + 0.5) / (doc_freq + 0.5))
                norm = freq * (_K1 + 1) / (
                    freq + _K1 * (1 - _B + _B * doc.length / self._avg_length)
                )
                score += idf * norm

            # Exact table-name hits are decisive and BM25 alone can under-weight
            # them when the name is a common word.
            if doc.name_tokens & set(terms):
                score += 1.5 * len(doc.name_tokens & set(terms))
            raw[name] = score

        peak = max(raw.values()) if raw else 0.0
        if peak <= 0:
            return {name: 0.0 for name in raw}
        return {name: value / peak for name, value in raw.items()}

    # -------------------------------------------------------------- retrieve

    def retrieve(
        self,
        question: str,
        *,
        hint: str = "",
        max_tables: int = 8,
        seed_threshold: float = 0.25,
        min_seeds: int = 1,
        expansion_hops: int = 2,
        min_edge_confidence: float = 0.6,
    ) -> RetrievedContext:
        """Choose the tables and relationships needed to answer ``question``.

        ``hint`` is extra domain knowledge supplied with the question (e.g.
        BIRD's evidence: "hometown refers to city"). It is scored together
        with the question, because it often names the columns and values the
        question only paraphrases.
        """
        search_text = f"{question} {hint}" if hint else question
        scores = self.score_tables(search_text)
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))

        seeds = [name for name, score in ranked if score >= seed_threshold]
        if len(seeds) < min_seeds:
            seeds = [name for name, _ in ranked[:min_seeds]]
        seeds = seeds[:max_tables]

        # If nothing matched at all, fall back to the best-connected tables so
        # the LLM still receives a usable schema rather than nothing.
        if not seeds:
            seeds = sorted(
                self.graph.tables,
                key=lambda t: -self.graph.graph.degree(t),
            )[:min(max_tables, 3)]

        selected = list(seeds)

        # Pull in the tables needed to join the seeds together.
        for bridge in self.graph.bridge(seeds, max_extra=max(0, max_tables - len(selected))):
            if bridge not in selected:
                selected.append(bridge)

        # Then neighbourhood expansion, nearest and best edges first. Two
        # hops by default: one hop reaches a link table (superpower ->
        # hero_power) but not the entity on its far side (superhero).
        if len(selected) < max_tables and expansion_hops > 0:
            expanded = self.graph.expand(
                selected,
                hops=expansion_hops,
                min_confidence=min_edge_confidence,
                max_tables=max_tables,
            )
            for name in expanded:
                if name not in selected and len(selected) < max_tables:
                    selected.append(name)

        # Vector rescue: only ever adds tables BM25 + graph expansion missed,
        # and only while there is still room under max_tables. It never
        # reorders or removes anything the deterministic pass already chose.
        vector_scores: dict[str, float] = {}
        if len(selected) < max_tables and self._vector_index.available:
            vector_scores = self._vector_index.similarity(question_tokens(search_text))
            for name, sim in sorted(vector_scores.items(), key=lambda kv: -kv[1]):
                if len(selected) >= max_tables:
                    break
                if sim < 0.8 or name in selected:
                    continue
                selected.append(name)

        selected = selected[:max_tables]
        chosen = set(selected)

        tables = [t for t in self.snapshot.tables if t.name in chosen]
        # Preserve retrieval order, most relevant first.
        order = {name: i for i, name in enumerate(selected)}
        tables.sort(key=lambda t: order.get(t.name, len(order)))

        relationships = [
            r
            for r in self.snapshot.relationships
            if r.child_table in chosen and r.parent_table in chosen
        ]
        relationships.sort(key=lambda r: -r.confidence)

        join_paths: list[JoinPath] = self.graph.connect(selected)

        return RetrievedContext(
            question=question,
            tables=tables,
            relationships=relationships,
            join_paths=join_paths,
            scores={
                name: scores.get(name, 0.0) or vector_scores.get(name, 0.0)
                for name in selected
            },
            seed_tables=list(seeds),
            expanded_tables=[t for t in selected if t not in seeds],
        )

    # ------------------------------------------------------------ prompt view

    def render_schema(
        self,
        context: RetrievedContext,
        *,
        include_examples: bool = True,
        max_examples: int = 3,
    ) -> str:
        """Render a retrieved context as compact DDL-ish text for the LLM."""
        lines: list[str] = []
        for table in context.tables:
            lines.append(f"TABLE {table.name}  -- {table.row_count:,} rows")
            for col in table.columns:
                flags: list[str] = []
                if col.is_primary_key:
                    flags.append("PK")
                elif col.is_unique:
                    flags.append("UNIQUE")
                if not col.nullable:
                    flags.append("NOT NULL")
                marker = f" [{', '.join(flags)}]" if flags else ""

                detail = ""
                if include_examples and col.example_values:
                    shown = ", ".join(
                        repr(v) for v in col.example_values[:max_examples]
                    )
                    detail = f"  -- e.g. {shown}"
                elif col.min_value is not None and col.max_value is not None:
                    detail = f"  -- range {col.min_value} .. {col.max_value}"

                lines.append(f"  {col.name} {col.data_type}{marker}{detail}")
            lines.append("")

        if context.relationships:
            lines.append("RELATIONSHIPS (confidence in brackets):")
            for rel in context.relationships:
                tag = "declared" if rel.declared else f"inferred {rel.confidence:.2f}"
                hint = f"  -- {rel.join_hint}" if rel.join_hint else ""
                lines.append(
                    f"  {rel.child_table}.{rel.child_column} -> "
                    f"{rel.parent_table}.{rel.parent_column}  [{tag}]{hint}"
                )
            lines.append("")

        if context.join_paths:
            lines.append("KNOWN JOIN PATHS:")
            for path in context.join_paths:
                if len(path.tables) > 1:
                    lines.append(f"  {path.describe()}  [{path.confidence:.2f}]")
            lines.append("")

        return "\n".join(lines).strip()


def hypothesis_subjects(context: RetrievedContext) -> list[str]:
    """The memory subjects a query built on this context depends on.

    Used to confirm or refute the right beliefs after execution.
    """
    subjects = [r.key for r in context.relationships]
    subjects.extend(t.name for t in context.tables)
    return sorted(set(subjects))
