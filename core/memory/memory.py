#!/usr/bin/env python3
"""
AIOS Memory Engine — Standalone module
Handles persistent storage and retrieval of AI interactions and context.
Can be imported by daemon or used standalone.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional
import os


AIOS_DIR   = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
MEMORY_DB  = AIOS_DIR / "memory" / "memory.db"


class MemoryEngine:
    """SQLite-backed memory store for AIOS interactions and context."""

    def __init__(self, db_path: Path = MEMORY_DB):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS interactions (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    role        TEXT NOT NULL CHECK(role IN ('user','assistant','system')),
                    content     TEXT NOT NULL,
                    model       TEXT,
                    session_id  TEXT,
                    tags        TEXT DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS context_facts (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    fact_type   TEXT NOT NULL,
                    value       TEXT NOT NULL,
                    ttl_seconds INTEGER DEFAULT 3600,
                    source      TEXT
                );

                CREATE TABLE IF NOT EXISTS agent_tasks (
                    id          TEXT PRIMARY KEY,
                    timestamp   TEXT NOT NULL,
                    agent       TEXT NOT NULL,
                    description TEXT NOT NULL,
                    status      TEXT NOT NULL,
                    result      TEXT,
                    steps       TEXT DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    title       TEXT,
                    content     TEXT NOT NULL,
                    tags        TEXT DEFAULT '[]'
                );

                CREATE INDEX IF NOT EXISTS idx_interactions_ts
                    ON interactions(timestamp DESC);
                CREATE INDEX IF NOT EXISTS idx_interactions_role
                    ON interactions(role);
                CREATE INDEX IF NOT EXISTS idx_context_facts_type
                    ON context_facts(fact_type);
                CREATE INDEX IF NOT EXISTS idx_agent_tasks_ts
                    ON agent_tasks(timestamp DESC);
            """)

    # ── Interactions ──────────────────────────────────────────────────────────
    def save(self, role: str, content: str, model: str = None,
             session_id: str = None, tags: list = None) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO interactions (timestamp, role, content, model, session_id, tags) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (datetime.now().isoformat(), role, content, model,
                 session_id, json.dumps(tags or [])),
            )
            return cur.lastrowid

    def recent(self, limit: int = 20, role: str = None) -> list[dict]:
        with self._conn() as conn:
            if role:
                rows = conn.execute(
                    "SELECT * FROM interactions WHERE role=? ORDER BY timestamp DESC LIMIT ?",
                    (role, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM interactions ORDER BY timestamp DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def search(self, query: str, limit: int = 10) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM interactions WHERE content LIKE ? ORDER BY timestamp DESC LIMIT ?",
                (f"%{query}%", limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        with self._conn() as conn:
            total   = conn.execute("SELECT COUNT(*) FROM interactions").fetchone()[0]
            by_role = conn.execute(
                "SELECT role, COUNT(*) as n FROM interactions GROUP BY role"
            ).fetchall()
            first   = conn.execute(
                "SELECT timestamp FROM interactions ORDER BY timestamp ASC LIMIT 1"
            ).fetchone()
        return {
            "total":    total,
            "by_role":  {r["role"]: r["n"] for r in by_role},
            "first_at": first[0] if first else None,
        }

    # ── Context Facts ─────────────────────────────────────────────────────────
    def set_fact(self, fact_type: str, value: str, ttl: int = 3600, source: str = None):
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO context_facts (timestamp, fact_type, value, ttl_seconds, source) "
                "VALUES (?, ?, ?, ?, ?)",
                (datetime.now().isoformat(), fact_type, value, ttl, source),
            )

    def get_facts(self, fact_type: str = None) -> list[dict]:
        with self._conn() as conn:
            if fact_type:
                rows = conn.execute(
                    "SELECT * FROM context_facts WHERE fact_type=? ORDER BY timestamp DESC LIMIT 20",
                    (fact_type,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM context_facts ORDER BY timestamp DESC LIMIT 50"
                ).fetchall()
        return [dict(r) for r in rows]

    # ── Agent Tasks ───────────────────────────────────────────────────────────
    def save_task(self, task_id: str, agent: str, description: str,
                  status: str, result: str = None, steps: list = None):
        with self._conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO agent_tasks "
                "(id, timestamp, agent, description, status, result, steps) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (task_id, datetime.now().isoformat(), agent, description,
                 status, result, json.dumps(steps or [])),
            )

    def recent_tasks(self, limit: int = 10) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_tasks ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Notes ─────────────────────────────────────────────────────────────────
    def add_note(self, content: str, title: str = None, tags: list = None) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO notes (timestamp, title, content, tags) VALUES (?, ?, ?, ?)",
                (datetime.now().isoformat(), title, content, json.dumps(tags or [])),
            )
            return cur.lastrowid

    def get_notes(self, limit: int = 20) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM notes ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Export ────────────────────────────────────────────────────────────────
    def export_json(self, output_path: Path):
        data = {
            "exported_at":   datetime.now().isoformat(),
            "interactions":  self.recent(limit=10000),
            "context_facts": self.get_facts(),
            "agent_tasks":   self.recent_tasks(limit=1000),
            "notes":         self.get_notes(limit=1000),
        }
        output_path.write_text(json.dumps(data, indent=2))
        return output_path


if __name__ == "__main__":
    mem = MemoryEngine()
    mem.save("user", "hello, testing memory engine")
    mem.save("assistant", "Memory engine is working fine!")
    mem.set_fact("active_project", "aios")

    print("Stats:", mem.stats())
    print("Recent:", mem.recent(5))
    print("Facts:", mem.get_facts())
