#!/usr/bin/env python3
"""
AIOS Semantic Memory
Stores and retrieves knowledge by meaning, not just keywords.

Uses embeddings to find conceptually related information —
so "I build web apps" connects to "React", "APIs", "Node.js"
even without those exact words.

Stores:
  - Distilled knowledge from conversations
  - File summaries and content
  - Concepts the owner cares about
  - Relationships between ideas

Falls back to keyword search if vector libraries unavailable.
"""

import json
import logging
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.memory.semantic")

AIOS_DIR    = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
SEMANTIC_DB = AIOS_DIR / "memory" / "semantic.db"

# Try to load vector search libraries
VECTORS_AVAILABLE = False
try:
    import numpy as np
    VECTORS_AVAILABLE = True
    logger.info("NumPy available — vector similarity enabled")
except ImportError:
    logger.info("NumPy not available — falling back to keyword search")


@dataclass
class KnowledgeChunk:
    """A piece of knowledge with its embedding vector."""
    id:          int    = 0
    timestamp:   str    = field(default_factory=lambda: datetime.now().isoformat())
    content:     str    = ""
    summary:     str    = ""
    source:      str    = ""    # conversation/file/web/user_stated
    chunk_type:  str    = ""    # fact/concept/preference/skill/project/command
    tags:        list   = field(default_factory=list)
    importance:  float  = 0.5
    access_count:int    = 0
    last_accessed:str   = ""
    embedding:   list   = field(default_factory=list)   # stored separately


class SemanticMemory:
    """
    Vector-enhanced knowledge store.
    Stores knowledge chunks with optional embeddings for semantic search.
    Falls back gracefully to keyword search.
    """

    def __init__(self, db_path: Path = SEMANTIC_DB):
        self.db_path        = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._embedder      = None
        self._embeddings:   dict[int, list] = {}   # id → embedding vector
        self._init_db()
        self._try_load_embedder()

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS knowledge (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp     TEXT NOT NULL,
                    content       TEXT NOT NULL,
                    summary       TEXT DEFAULT '',
                    source        TEXT DEFAULT 'unknown',
                    chunk_type    TEXT DEFAULT 'fact',
                    tags          TEXT DEFAULT '[]',
                    importance    REAL DEFAULT 0.5,
                    access_count  INTEGER DEFAULT 0,
                    last_accessed TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS embeddings (
                    knowledge_id  INTEGER PRIMARY KEY REFERENCES knowledge(id),
                    vector_json   TEXT NOT NULL,
                    model         TEXT DEFAULT 'local'
                );

                CREATE TABLE IF NOT EXISTS concept_graph (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    concept_a     TEXT NOT NULL,
                    concept_b     TEXT NOT NULL,
                    relationship  TEXT NOT NULL,
                    strength      REAL DEFAULT 0.5,
                    evidence      TEXT
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts
                    USING fts5(content, summary, tags, content=knowledge, content_rowid=id);

                CREATE TRIGGER IF NOT EXISTS knowledge_ai AFTER INSERT ON knowledge BEGIN
                    INSERT INTO knowledge_fts(rowid, content, summary, tags)
                    VALUES (new.id, new.content, new.summary, new.tags);
                END;

                CREATE INDEX IF NOT EXISTS idx_knowledge_type ON knowledge(chunk_type);
                CREATE INDEX IF NOT EXISTS idx_knowledge_ts   ON knowledge(timestamp DESC);
                CREATE INDEX IF NOT EXISTS idx_knowledge_imp  ON knowledge(importance DESC);
            """)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _try_load_embedder(self):
        """Try to load a local embedding model."""
        try:
            from sentence_transformers import SentenceTransformer
            self._embedder = SentenceTransformer("all-MiniLM-L6-v2")
            logger.info("Embedding model loaded: all-MiniLM-L6-v2")
            self._load_embeddings()
        except ImportError:
            logger.info("sentence-transformers not installed — using keyword search")
        except Exception as e:
            logger.warning(f"Embedding model load failed: {e}")

    def _load_embeddings(self):
        """Load all stored embeddings into memory for fast search."""
        with self._conn() as conn:
            rows = conn.execute("SELECT knowledge_id, vector_json FROM embeddings").fetchall()
        for row in rows:
            try:
                self._embeddings[row["knowledge_id"]] = json.loads(row["vector_json"])
            except Exception:
                pass
        logger.info(f"Loaded {len(self._embeddings)} embeddings into memory")

    def _embed(self, text: str) -> Optional[list]:
        """Generate embedding for text."""
        if not self._embedder:
            return None
        try:
            vec = self._embedder.encode(text, normalize_embeddings=True)
            return vec.tolist()
        except Exception as e:
            logger.debug(f"Embedding error: {e}")
            return None

    def _cosine_similarity(self, vec_a: list, vec_b: list) -> float:
        """Cosine similarity between two vectors."""
        if not VECTORS_AVAILABLE:
            return 0.0
        try:
            import numpy as np
            a = np.array(vec_a)
            b = np.array(vec_b)
            return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-10))
        except Exception:
            return 0.0

    # ── Store Knowledge ───────────────────────────────────────────────────────
    def store(self, content: str, summary: str = "",
              source: str = "unknown", chunk_type: str = "fact",
              tags: list = None, importance: float = 0.5) -> int:
        """Store a knowledge chunk with optional embedding."""
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO knowledge
                   (timestamp, content, summary, source, chunk_type, tags, importance)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(),
                    content,
                    summary,
                    source,
                    chunk_type,
                    json.dumps(tags or []),
                    importance,
                )
            )
            kid = cur.lastrowid

        # Generate and store embedding asynchronously
        embedding = self._embed(content + " " + summary)
        if embedding:
            self._embeddings[kid] = embedding
            with self._conn() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO embeddings (knowledge_id, vector_json) VALUES (?, ?)",
                    (kid, json.dumps(embedding))
                )

        return kid

    def store_concept_relationship(self, concept_a: str, concept_b: str,
                                    relationship: str, strength: float = 0.7,
                                    evidence: str = ""):
        """Store a relationship between two concepts."""
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO concept_graph
                   (concept_a, concept_b, relationship, strength, evidence)
                   VALUES (?, ?, ?, ?, ?)""",
                (concept_a.lower(), concept_b.lower(), relationship, strength, evidence)
            )

    # ── Retrieve Knowledge ────────────────────────────────────────────────────
    def search(self, query: str, limit: int = 10,
               chunk_type: str = None, min_importance: float = 0.0) -> list[dict]:
        """
        Search knowledge — uses semantic similarity if available,
        falls back to keyword search.
        """
        if self._embedder and self._embeddings:
            return self._semantic_search(query, limit, chunk_type, min_importance)
        else:
            return self._keyword_search(query, limit, chunk_type, min_importance)

    def _semantic_search(self, query: str, limit: int,
                          chunk_type: str, min_importance: float) -> list[dict]:
        """Vector similarity search."""
        query_vec = self._embed(query)
        if not query_vec:
            return self._keyword_search(query, limit, chunk_type, min_importance)

        # Score all embeddings
        scored = []
        for kid, vec in self._embeddings.items():
            score = self._cosine_similarity(query_vec, vec)
            scored.append((kid, score))

        # Sort by score, take top candidates
        scored.sort(key=lambda x: x[1], reverse=True)
        top_ids = [kid for kid, score in scored[:limit * 2] if score > 0.3]

        if not top_ids:
            return self._keyword_search(query, limit, chunk_type, min_importance)

        # Fetch from DB
        placeholders = ",".join("?" * len(top_ids))
        with self._conn() as conn:
            query_sql = f"""
                SELECT * FROM knowledge
                WHERE id IN ({placeholders})
                AND importance >= ?
            """
            params = top_ids + [min_importance]
            if chunk_type:
                query_sql += " AND chunk_type=?"
                params.append(chunk_type)
            rows = conn.execute(query_sql, params).fetchall()

        # Sort by similarity score
        id_to_score = dict(scored)
        results = sorted(
            [dict(r) for r in rows],
            key=lambda x: id_to_score.get(x["id"], 0),
            reverse=True
        )

        # Update access counts
        self._update_access(top_ids[:limit])
        return results[:limit]

    def _keyword_search(self, query: str, limit: int,
                         chunk_type: str, min_importance: float) -> list[dict]:
        """Fallback keyword search using SQLite FTS5."""
        with self._conn() as conn:
            try:
                base_sql = """
                    SELECT k.* FROM knowledge k
                    JOIN knowledge_fts fts ON k.id = fts.rowid
                    WHERE knowledge_fts MATCH ?
                    AND k.importance >= ?
                """
                params = [query, min_importance]
                if chunk_type:
                    base_sql += " AND k.chunk_type=?"
                    params.append(chunk_type)
                base_sql += " ORDER BY rank LIMIT ?"
                params.append(limit)
                rows = conn.execute(base_sql, params).fetchall()
            except Exception:
                # Final fallback: LIKE
                rows = conn.execute(
                    """SELECT * FROM knowledge
                       WHERE (content LIKE ? OR summary LIKE ?)
                       AND importance >= ?
                       ORDER BY importance DESC, timestamp DESC LIMIT ?""",
                    (f"%{query}%", f"%{query}%", min_importance, limit)
                ).fetchall()

        return [dict(r) for r in rows]

    def _update_access(self, ids: list[int]):
        """Update access counts for retrieved knowledge."""
        if not ids:
            return
        now = datetime.now().isoformat()
        with self._conn() as conn:
            for kid in ids:
                conn.execute(
                    "UPDATE knowledge SET access_count=access_count+1, last_accessed=? WHERE id=?",
                    (now, kid)
                )

    def get_by_type(self, chunk_type: str, limit: int = 20) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge WHERE chunk_type=? ORDER BY importance DESC LIMIT ?",
                (chunk_type, limit)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_concepts(self, concept: str) -> list[dict]:
        """Get all relationships for a concept."""
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM concept_graph
                   WHERE concept_a LIKE ? OR concept_b LIKE ?
                   ORDER BY strength DESC""",
                (f"%{concept}%", f"%{concept}%")
            ).fetchall()
        return [dict(r) for r in rows]

    def most_important(self, limit: int = 20) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge ORDER BY importance DESC, access_count DESC LIMIT ?",
                (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def context_for_query(self, query: str, limit: int = 5) -> str:
        """Format relevant knowledge as LLM context."""
        results = self.search(query, limit=limit)
        if not results:
            return ""
        lines = ["Relevant knowledge:"]
        for r in results:
            content = r.get("summary") or r.get("content", "")
            lines.append(f"  [{r['chunk_type']}] {content[:150]}")
        return "\n".join(lines)

    def stats(self) -> dict:
        with self._conn() as conn:
            total    = conn.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0]
            by_type  = conn.execute(
                "SELECT chunk_type, COUNT(*) n FROM knowledge GROUP BY chunk_type"
            ).fetchall()
            embedded = len(self._embeddings)
            concepts = conn.execute("SELECT COUNT(*) FROM concept_graph").fetchone()[0]
        return {
            "total_chunks":   total,
            "with_embeddings":embedded,
            "concept_links":  concepts,
            "by_type":        {r["chunk_type"]: r["n"] for r in by_type},
            "vector_search":  self._embedder is not None,
        }
