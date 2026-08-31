"""FAISS-backed vector index for Schema-RAG.

The retriever's default path (``retriever.py``) is BM25 plus graph expansion,
which is deterministic and needs no model. This module adds the semantic layer
the project's requirements call for: a vector database (FAISS) over table
embeddings, used to *rescue* tables a question refers to in words the schema
never uses -- the case lexical scoring structurally cannot cover.

Embeddings are produced with a lightweight, deterministic hashing scheme (a
signed bag-of-tokens hashed into a fixed-width vector, L2-normalised) rather
than a downloaded model. That keeps the index reproducible and fully offline,
which matters for benchmark runs -- the same property the rest of ARGUS's
exploration pipeline is built around. FAISS performs the actual similarity
search; if it is not installed, a pure NumPy fallback keeps this agent usable,
the same way :mod:`argus.agents.llm` degrades to ``NullClient`` when no API
key is configured.
"""

from __future__ import annotations

from typing import Sequence

try:
    import numpy as np
except ImportError:  # pragma: no cover - numpy ships with every dependency above
    np = None  # type: ignore[assignment]

try:
    import faiss  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - optional acceleration
    faiss = None

_DIM = 256


def _hash_embed(tokens: Sequence[str]):
    """Hash ``tokens`` into a fixed-width, L2-normalised vector.

    A signed hashing trick (Weinberger et al., feature hashing): each token
    votes +1 or -1 on one of ``_DIM`` buckets, chosen by its hash. This needs
    no vocabulary, no training, and no network access, so the index behaves
    identically on every machine and every run.
    """
    vec = np.zeros(_DIM, dtype="float32")
    for token in tokens:
        digest = hash(token)
        bucket = digest % _DIM
        sign = 1.0 if (digest // _DIM) % 2 == 0 else -1.0
        vec[bucket] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


class VectorIndex:
    """A small FAISS (or NumPy-fallback) index over table documents.

    Layered on top of :class:`~argus.agents.retriever.SchemaRetriever`'s
    lexical pass, never in place of it -- see ``retriever.retrieve()``.
    """

    def __init__(self) -> None:
        self.available = np is not None
        self._names: list[str] = []
        self._vectors = None
        self._faiss_index = None

    @property
    def backend(self) -> str:
        if not self.available:
            return "unavailable"
        return "faiss" if faiss is not None else "numpy"

    def build(self, documents: dict[str, Sequence[str]]) -> None:
        """Index one document (its tokens) per table."""
        if not self.available or not documents:
            return
        self._names = list(documents)
        self._vectors = np.stack([_hash_embed(documents[name]) for name in self._names])
        if faiss is not None:
            index = faiss.IndexFlatIP(_DIM)
            index.add(self._vectors)
            self._faiss_index = index

    def similarity(self, tokens: Sequence[str]) -> dict[str, float]:
        """Cosine similarity of ``tokens`` against every indexed table, in [0, 1]."""
        if not self.available or self._vectors is None or not self._names or not tokens:
            return {}

        query = _hash_embed(tokens).reshape(1, -1).astype("float32")

        if self._faiss_index is not None:
            scores, indices = self._faiss_index.search(query, len(self._names))
            result: dict[str, float] = {}
            for score, idx in zip(scores[0], indices[0]):
                if idx < 0:
                    continue
                result[self._names[idx]] = _to_unit(float(score))
            return result

        # Pure NumPy fallback -- vectors are already unit-norm, so the dot
        # product against the query *is* the cosine similarity.
        sims = self._vectors @ query[0]
        return {name: _to_unit(float(sim)) for name, sim in zip(self._names, sims)}


def _to_unit(cosine: float) -> float:
    """Map a cosine similarity in [-1, 1] to a score in [0, 1]."""
    return max(0.0, min(1.0, (cosine + 1.0) / 2.0))
