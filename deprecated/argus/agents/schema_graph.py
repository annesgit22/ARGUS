"""The schema graph agent.

Turns a :class:`SchemaSnapshot` into a NetworkX graph whose nodes are tables
and whose edges are believed foreign-key relationships. The graph answers the
two questions the rest of the pipeline keeps asking:

* *How do I get from table A to table B?* -- shortest join path, weighted so
  that high-confidence relationships are preferred over speculative ones.
* *What else is relevant to these tables?* -- neighbourhood expansion, which
  is how Schema-RAG grows a set of seed tables into a coherent context.

Everything here is deterministic.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

import networkx as nx

from ..models import JoinPath, Relationship, SchemaSnapshot, TableProfile

# Weight floor: a relationship of confidence 1.0 still costs something, so
# that a two-hop path is never preferred over a one-hop path.
_MIN_EDGE_WEIGHT = 0.05


def edge_weight(confidence: float) -> float:
    """Convert a confidence in ``(0, 1]`` into a shortest-path cost.

    Uses ``-log(confidence)`` so that the cost of a path is the negative log of
    the product of its edge confidences -- minimising cost therefore maximises
    the joint confidence of the whole path.
    """
    confidence = max(1e-6, min(1.0, confidence))
    return _MIN_EDGE_WEIGHT - math.log(confidence)


@dataclass
class TableNeighbour:
    table: str
    via: Relationship
    confidence: float


class SchemaGraph:
    """A queryable relationship graph over one database."""

    def __init__(self, snapshot: SchemaSnapshot) -> None:
        self.snapshot = snapshot
        self.graph = nx.MultiGraph()
        self._tables: dict[str, TableProfile] = {}
        self._build()

    # ---------------------------------------------------------------- build

    def _build(self) -> None:
        for table in self.snapshot.tables:
            self._tables[table.name.lower()] = table
            self.graph.add_node(
                table.name,
                row_count=table.row_count,
                column_count=len(table.columns),
                primary_key=list(table.primary_key),
            )

        for rel in self.snapshot.relationships:
            # Skip edges that point at a table we never profiled.
            if rel.child_table.lower() not in self._tables:
                continue
            if rel.parent_table.lower() not in self._tables:
                continue
            if rel.child_table.lower() == rel.parent_table.lower():
                # Self-references are kept as node metadata, not as edges;
                # they would otherwise create zero-length "paths".
                self.graph.nodes[rel.child_table].setdefault("self_references", []).append(
                    rel.to_dict()
                )
                continue
            self.graph.add_edge(
                rel.child_table,
                rel.parent_table,
                key=rel.key,
                relationship=rel,
                weight=edge_weight(rel.confidence),
                confidence=rel.confidence,
            )

    # ---------------------------------------------------------------- basics

    @property
    def tables(self) -> list[str]:
        return list(self.graph.nodes)

    def has_table(self, name: str) -> bool:
        return name.lower() in self._tables

    def table(self, name: str) -> TableProfile | None:
        return self._tables.get(name.lower())

    def resolve(self, name: str) -> str | None:
        """Map a case-insensitive table name onto its canonical spelling."""
        profile = self._tables.get(name.lower())
        return profile.name if profile else None

    def relationships_for(self, table: str) -> list[Relationship]:
        canonical = self.resolve(table)
        if canonical is None:
            return []
        found = [
            data["relationship"]
            for _, _, data in self.graph.edges(canonical, data=True)
        ]
        found.extend(
            Relationship(**{k: v for k, v in _rel_from_dict(d).items()})
            for d in self.graph.nodes[canonical].get("self_references", [])
        )
        return sorted(found, key=lambda r: (-r.confidence, r.key))

    def neighbours(self, table: str, min_confidence: float = 0.0) -> list[TableNeighbour]:
        canonical = self.resolve(table)
        if canonical is None:
            return []
        out: list[TableNeighbour] = []
        for _, other, data in self.graph.edges(canonical, data=True):
            if data["confidence"] < min_confidence:
                continue
            out.append(
                TableNeighbour(
                    table=other, via=data["relationship"], confidence=data["confidence"]
                )
            )
        return sorted(out, key=lambda n: -n.confidence)

    # ------------------------------------------------------------ join paths

    def join_path(self, source: str, target: str) -> JoinPath | None:
        """Highest-confidence path between two tables, or ``None``."""
        src = self.resolve(source)
        dst = self.resolve(target)
        if src is None or dst is None:
            return None
        if src == dst:
            return JoinPath(tables=[src], edges=[], confidence=1.0)
        try:
            nodes = nx.shortest_path(self.graph, src, dst, weight="weight")
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None
        return self._materialise_path(nodes)

    def connect(self, tables: Sequence[str]) -> list[JoinPath]:
        """Join paths linking every pair in ``tables`` that is reachable.

        Returns the minimal set of paths needed to tie the group together:
        each table is connected to the group via its cheapest route, which is
        what an actual SQL query would need.
        """
        canonical = [t for t in (self.resolve(x) for x in tables) if t]
        unique = list(dict.fromkeys(canonical))
        if len(unique) < 2:
            return []

        paths: list[JoinPath] = []
        seen: set[tuple[str, ...]] = set()
        for a, b in itertools.combinations(unique, 2):
            path = self.join_path(a, b)
            if path is None:
                continue
            key = tuple(path.tables)
            reverse = tuple(reversed(path.tables))
            if key in seen or reverse in seen:
                continue
            seen.add(key)
            paths.append(path)
        return sorted(paths, key=lambda p: (len(p.tables), -p.confidence))

    def _materialise_path(self, nodes: Sequence[str]) -> JoinPath:
        edges: list[Relationship] = []
        confidence = 1.0
        for a, b in zip(nodes, nodes[1:]):
            best = self._best_edge(a, b)
            if best is None:  # pragma: no cover - shortest_path guarantees one
                continue
            edges.append(best)
            confidence *= best.confidence
        return JoinPath(tables=list(nodes), edges=edges, confidence=confidence)

    def _best_edge(self, a: str, b: str) -> Relationship | None:
        candidates = self.graph.get_edge_data(a, b) or {}
        best: Relationship | None = None
        for data in candidates.values():
            rel = data["relationship"]
            if best is None or rel.confidence > best.confidence:
                best = rel
        return best

    # ------------------------------------------------------------ expansion

    def expand(
        self,
        seeds: Iterable[str],
        *,
        hops: int = 1,
        min_confidence: float = 0.6,
        max_tables: int = 12,
    ) -> list[str]:
        """Grow a seed set outward along high-confidence edges.

        This is the graph half of Schema-RAG: lexical matching finds the seed
        tables, and this walks the relationships to pull in whatever a query
        would have to join through.
        """
        frontier = [t for t in (self.resolve(s) for s in seeds) if t]
        collected = list(dict.fromkeys(frontier))

        for _ in range(max(0, hops)):
            if len(collected) >= max_tables:
                break
            next_frontier: list[tuple[str, float]] = []
            for node in frontier:
                for neighbour in self.neighbours(node, min_confidence=min_confidence):
                    if neighbour.table not in collected:
                        next_frontier.append((neighbour.table, neighbour.confidence))
            if not next_frontier:
                break
            next_frontier.sort(key=lambda pair: -pair[1])
            frontier = []
            for name, _ in next_frontier:
                if name in collected:
                    continue
                collected.append(name)
                frontier.append(name)
                if len(collected) >= max_tables:
                    break
        return collected

    def bridge(self, tables: Sequence[str], max_extra: int = 3) -> list[str]:
        """Intermediate tables needed to connect ``tables`` into one component.

        A question about singers and concerts needs ``singer_in_concert`` even
        though the question never names it.
        """
        canonical = [t for t in (self.resolve(x) for x in tables) if t]
        unique = list(dict.fromkeys(canonical))
        extra: list[str] = []
        for a, b in itertools.combinations(unique, 2):
            path = self.join_path(a, b)
            if path is None:
                continue
            for node in path.tables:
                if node not in unique and node not in extra:
                    extra.append(node)
                    if len(extra) >= max_extra:
                        return extra
        return extra

    # ------------------------------------------------------------- reporting

    def components(self) -> list[list[str]]:
        """Connected groups of tables. More than one means isolated islands."""
        return [sorted(c) for c in nx.connected_components(self.graph)]

    def orphan_tables(self) -> list[str]:
        """Tables with no believed relationship to anything else."""
        return sorted(n for n in self.graph.nodes if self.graph.degree(n) == 0)

    def to_dict(self) -> dict[str, Any]:
        """A JSON view of the graph for the UI."""
        nodes = []
        for name in sorted(self.graph.nodes):
            profile = self.table(name)
            nodes.append(
                {
                    "id": name,
                    "row_count": profile.row_count if profile else 0,
                    "column_count": len(profile.columns) if profile else 0,
                    "primary_key": profile.primary_key if profile else [],
                    "degree": self.graph.degree(name),
                    "self_reference_count": len(
                        self.graph.nodes[name].get("self_references", [])
                    ),
                }
            )
        edges = []
        for a, b, data in self.graph.edges(data=True):
            rel: Relationship = data["relationship"]
            edges.append(
                {
                    "source": a,
                    "target": b,
                    "confidence": round(rel.confidence, 4),
                    "declared": rel.declared,
                    "label": f"{rel.child_column} = {rel.parent_column}",
                    "relationship": rel.to_dict(),
                }
            )
        # Self-references live on the nodes (see _build) so they never become
        # zero-length join paths; they are exported separately for the UI.
        self_references = []
        for name in sorted(self.graph.nodes):
            for d in self.graph.nodes[name].get("self_references", []):
                self_references.append(
                    {
                        "table": name,
                        "confidence": round(d["confidence"], 4),
                        "declared": "declared" in (d.get("sources") or []),
                        "label": f"{d['child_column']} = {d['parent_column']}",
                        "relationship": d,
                    }
                )
        return {
            "nodes": nodes,
            "edges": edges,
            "self_references": self_references,
            "components": self.components(),
            "orphans": self.orphan_tables(),
        }


def _rel_from_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Rebuild Relationship kwargs from the dict form stored on a node."""
    from ..models import EvidenceSource

    return {
        "child_table": data["child_table"],
        "child_column": data["child_column"],
        "parent_table": data["parent_table"],
        "parent_column": data["parent_column"],
        "confidence": data["confidence"],
        "sources": [EvidenceSource(s) for s in data.get("sources", [])],
        "inclusion": data.get("inclusion"),
        "parent_uniqueness": data.get("parent_uniqueness"),
        "name_similarity": data.get("name_similarity"),
        "sampled": data.get("sampled", False),
        "notes": data.get("notes", ""),
    }
