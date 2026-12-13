"""FAISS-backed vector index for Schema-RAG.

The retriever's default path (``retriever.py``) is BM25 plus graph expansion,
which is deterministic and needs no model. This module layers a vector index
(FAISS) over the same per-table token documents and uses it to *rescue*
tables that lexical scoring plus graph expansion left out.

What it can and cannot do should be stated plainly. Embeddings are produced
with a deterministic hashing scheme (a signed bag-of-tokens hashed into a
fixed-width vector, L2-normalised) rather than a trained model. That keeps
the index reproducible and fully offline, but a bag of hashed tokens has no
notion of meaning: "buyer" and "customer" are unrelated buckets, so the
layer does **not** match synonyms. Its cosine similarity rises only with
shared tokens, so it can add a table whose vocabulary overlaps a question's
heavily -- a different weighting of the same lexical evidence BM25 uses, not
a semantic one. Real synonym matching needs a learned embedding model
(sentence-transformers, fastembed), which this offline build does not ship.

FAISS performs the similarity search; if it is not installed, a pure NumPy
fallback keeps this agent usable, the same way :mod:`argus.agents.llm`
degrades to ``NullClient`` when no API key is configured.
"""

from __future__ import annotations

import hashlib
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
    no vocabulary, no training, and no network access.

    The hash must be a fixed digest, not Python's ``hash()``: string hashing
    is salted per process (``PYTHONHASHSEED``), so ``hash()`` would put the
    same token in a different bucket on every run, and the tables the rescue
    layer adds would change from run to run. BLAKE2b is stable across runs,
    machines, and Python versions.
    """
    vec = np.zeros(_DIM, dtype="float32")
    for token in tokens:
        digest = _token_digest(token)
        bucket = digest % _DIM
        sign = 1.0 if (digest // _DIM) % 2 == 0 else -1.0
        vec[bucket] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def _token_digest(token: str) -> int:
    """A stable 64-bit hash of one token."""
    return int.from_bytes(
        hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "little"
    )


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
