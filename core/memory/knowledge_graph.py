#!/usr/bin/env python3
"""
AIOS Knowledge Graph Engine
Entity-relationship reasoning over memory.

Unlike flat vector search, a knowledge graph enables:
  - "Who did I work with on the project last week?" (entity + relationship + time)
  - "What libraries does my main project use?" (entity → uses → entity)
  - "Show me all bugs related to the database module" (entity → has_bug → entity)

Built with NetworkX for graph operations + SQLite for persistence.
"""

import json
import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

import networkx as nx

logger = logging.getLogger("aios.knowledge_graph")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
KG_DB = AIOS_DIR / "memory" / "knowledge_graph.db"


class KnowledgeGraphEngine:
    """
    Knowledge graph for AIOS memory.
    Stores entities (nodes) and relationships (edges) with metadata.
    """

    def __init__(self):
        self.graph = nx.MultiDiGraph()
        self._entity_count = 0
        self._relation_count = 0
        self._init_db()
        self._load_from_db()

    def _init_db(self):
        KG_DB.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(KG_DB) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS entities (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    name        TEXT NOT NULL UNIQUE,
                    entity_type TEXT NOT NULL,
                    properties  TEXT,
                    created     TEXT NOT NULL,
                    updated     TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS relationships (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    source      TEXT NOT NULL,
                    target      TEXT NOT NULL,
                    relation    TEXT NOT NULL,
                    properties  TEXT,
                    created     TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_entities_type ON entities(entity_type);
                CREATE INDEX IF NOT EXISTS idx_rel_source ON relationships(source);
                CREATE INDEX IF NOT EXISTS idx_rel_target ON relationships(target);
            """)

    def _load_from_db(self):
        with sqlite3.connect(KG_DB) as conn:
            conn.row_factory = sqlite3.Row
            for row in conn.execute("SELECT * FROM entities"):
                props = json.loads(row["properties"] or "{}")
                self.graph.add_node(
                    row["name"],
                    entity_type=row["entity_type"],
                    **props,
                )
                self._entity_count += 1
            for row in conn.execute("SELECT * FROM relationships"):
                props = json.loads(row["properties"] or "{}")
                self.graph.add_edge(
                    row["source"],
                    row["target"],
                    key=row["relation"],
                    relation=row["relation"],
                    **props,
                )
                self._relation_count += 1
        logger.info(f"Knowledge graph loaded: {self._entity_count} entities, {self._relation_count} relationships")

    def add_entity(self, name: str, entity_type: str, properties: dict = None) -> str:
        """Add an entity (node) to the knowledge graph."""
        now = datetime.now().isoformat()
        props = properties or {}

        if self.graph.has_node(name):
            existing = self.graph.nodes[name]
            if existing.get("entity_type") != entity_type:
                self.graph.nodes[name]["entity_type"] = entity_type
            self.graph.nodes[name].update(props)
            self.graph.nodes[name]["updated"] = now
        else:
            self.graph.add_node(name, entity_type=entity_type, created=now, updated=now, **props)
            self._entity_count += 1

        with sqlite3.connect(KG_DB) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO entities (name, entity_type, properties, created, updated) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, entity_type, json.dumps(props), now, now),
            )

        return name

    def add_relationship(self, source: str, target: str, relation: str,
                         properties: dict = None) -> bool:
        """Add a relationship (edge) between two entities."""
        self.add_entity(source, "unknown")
        self.add_entity(target, "unknown")

        now = datetime.now().isoformat()
        props = properties or {}

        self.graph.add_edge(source, target, key=relation, relation=relation, created=now, **props)
        self._relation_count += 1

        with sqlite3.connect(KG_DB) as conn:
            conn.execute(
                "INSERT INTO relationships (source, target, relation, properties, created) "
                "VALUES (?, ?, ?, ?, ?)",
                (source, target, relation, json.dumps(props), now),
            )

        return True

    def query(self, entity_name: str, relation: str = None,
              direction: str = "out") -> list[dict]:
        """
        Query the knowledge graph.

        Args:
            entity_name: The entity to query
            relation: Optional relation filter
            direction: "out" (entity→?), "in" (?→entity), "both"

        Returns:
            List of related entities with relationship info
        """
        if not self.graph.has_node(entity_name):
            return []

        results = []

        if direction in ("out", "both"):
            for _, target, data in self.graph.out_edges(entity_name, data=True):
                rel = data.get("relation", "")
                if relation and rel != relation:
                    continue
                results.append({
                    "source": entity_name,
                    "target": target,
                    "relation": rel,
                    "properties": {k: v for k, v in data.items() if k not in ("relation", "key")},
                })

        if direction in ("in", "both"):
            for source, _, data in self.graph.in_edges(entity_name, data=True):
                rel = data.get("relation", "")
                if relation and rel != relation:
                    continue
                results.append({
                    "source": source,
                    "target": entity_name,
                    "relation": rel,
                    "properties": {k: v for k, v in data.items() if k not in ("relation", "key")},
                })

        return results

    def find_path(self, source: str, target: str, max_depth: int = 3) -> list[dict]:
        """Find a path between two entities."""
        if not self.graph.has_node(source) or not self.graph.has_node(target):
            return []

        try:
            path = nx.shortest_path(self.graph, source, target)
            if len(path) > max_depth + 1:
                return []

            result = []
            for i in range(len(path) - 1):
                edge_data = self.graph[path[i]][path[i + 1]]
                first_key = next(iter(edge_data))
                data = edge_data[first_key]
                result.append({
                    "from": path[i],
                    "to": path[i + 1],
                    "relation": data.get("relation", "related_to"),
                })
            return result
        except nx.NetworkXNoPath:
            return []

    def find_by_type(self, entity_type: str) -> list[str]:
        """Find all entities of a given type."""
        return [
            node for node, data in self.graph.nodes(data=True)
            if data.get("entity_type") == entity_type
        ]

    def find_by_property(self, key: str, value: str) -> list[str]:
        """Find entities with a specific property value."""
        return [
            node for node, data in self.graph.nodes(data=True)
            if data.get(key) == value
        ]

    def extract_from_text(self, text: str, llm_client=None) -> list[dict]:
        """
        Extract entities and relationships from text using LLM.
        Returns list of extracted facts.
        """
        if not llm_client:
            return []

        try:
            import asyncio
            result = asyncio.get_event_loop().run_until_complete(
                llm_client.generate(
                    prompt=f"Extract entities and relationships from this text:\n\n{text}\n\n"
                           "Return JSON: {\"entities\": [{\"name\": \"\", \"type\": \"\"}], "
                           "\"relationships\": [{\"source\": \"\", \"target\": \"\", \"relation\": \"\"}]}",
                    system="Extract entities and relationships. Return only valid JSON.",
                )
            )

            import re
            clean = re.sub(r"```json|```", "", result).strip()
            data = json.loads(clean)

            extracted = []
            for entity in data.get("entities", []):
                self.add_entity(entity["name"], entity.get("type", "concept"))
                extracted.append({"type": "entity", **entity})

            for rel in data.get("relationships", []):
                self.add_relationship(rel["source"], rel["target"], rel["relation"])
                extracted.append({"type": "relationship", **rel})

            return extracted
        except Exception as e:
            logger.warning(f"Knowledge extraction failed: {e}")
            return []

    def get_context_for_query(self, query: str, max_entities: int = 5) -> str:
        """
        Generate context string for LLM queries based on relevant graph info.
        """
        query_words = query.lower().split()
        relevant_nodes = set()

        for word in query_words:
            for node in self.graph.nodes():
                if word in node.lower():
                    relevant_nodes.add(node)

        context_parts = []
        for node in list(relevant_nodes)[:max_entities]:
            relations = self.query(node)
            if relations:
                rel_strs = [f"  - {r['relation']} → {r['target']}" for r in relations[:5]]
                context_parts.append(f"{node}:\n" + "\n".join(rel_strs))

        if context_parts:
            return "Knowledge graph context:\n" + "\n".join(context_parts)
        return ""

    def stats(self) -> dict:
        return {
            "entities": self.graph.number_of_nodes(),
            "relationships": self.graph.number_of_edges(),
            "entity_types": len(set(
                d.get("entity_type", "unknown")
                for _, d in self.graph.nodes(data=True)
            )),
            "relation_types": len(set(
                d.get("relation", "")
                for _, _, d in self.graph.edges(data=True)
            )),
        }

    def export_graph(self) -> dict:
        """Export the entire graph as JSON."""
        nodes = []
        for node, data in self.graph.nodes(data=True):
            nodes.append({"name": node, **data})

        edges = []
        for source, target, data in self.graph.edges(data=True):
            edges.append({"source": source, "target": target, **data})

        return {"nodes": nodes, "edges": edges}
