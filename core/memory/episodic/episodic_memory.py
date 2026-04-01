#!/usr/bin/env python3
"""
AIOS Episodic Memory
Remembers specific events, conversations, and experiences.
Like a human's autobiographical memory — "what happened when".

Stores:
  - Every conversation with context
  - System events and actions taken
  - Problems solved (and how)
  - Mistakes made (and corrections)
  - Important moments flagged by user

Retrieval:
  - By time (recent, this week, last month)
  - By topic (semantic search)
  - By type (conversations, actions, errors)
  - By importance (flagged memories)
"""

import json
import logging
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.memory.episodic")

AIOS_DIR   = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
EPISODIC_DB = AIOS_DIR / "memory" / "episodic.db"


@dataclass
class Episode:
    """A single remembered event or experience."""
    id:           int             = 0
    timestamp:    str             = field(default_factory=lambda: datetime.now().isoformat())
    episode_type: str             = "conversation"   # conversation/action/event/error/insight
    title:        str             = ""
    content:      str             = ""
    summary:      str             = ""
    tags:         list            = field(default_factory=list)
    importance:   float           = 0.5    # 0.0-1.0
    flagged:      bool            = False  # user explicitly marked as important
    mode:         str             = "ASSISTANT"
    outcome:      str             = ""     # positive/negative/neutral
    related_ids:  list            = field(default_factory=list)
    metadata:     dict            = field(default_factory=dict)


class EpisodicMemory:
    """
    SQLite-backed episodic memory store.
    Efficiently stores and retrieves specific experiences.
    """

    def __init__(self, db_path: Path = EPISODIC_DB):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for better concurrent access
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS episodes (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp     TEXT NOT NULL,
                    episode_type  TEXT NOT NULL DEFAULT 'conversation',
                    title         TEXT NOT NULL,
                    content       TEXT NOT NULL,
                    summary       TEXT DEFAULT '',
                    tags          TEXT DEFAULT '[]',
                    importance    REAL DEFAULT 0.5,
                    flagged       INTEGER DEFAULT 0,
                    mode          TEXT DEFAULT 'ASSISTANT',
                    outcome       TEXT DEFAULT 'neutral',
                    related_ids   TEXT DEFAULT '[]',
                    metadata      TEXT DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS conversation_turns (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id    INTEGER REFERENCES episodes(id),
                    timestamp     TEXT NOT NULL,
                    role          TEXT NOT NULL,
                    content       TEXT NOT NULL,
                    model         TEXT,
                    tokens_est    INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS problem_solutions (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp     TEXT NOT NULL,
                    problem       TEXT NOT NULL,
                    solution      TEXT NOT NULL,
                    success       INTEGER DEFAULT 1,
                    tags          TEXT DEFAULT '[]',
                    episode_id    INTEGER REFERENCES episodes(id)
                );

                CREATE TABLE IF NOT EXISTS error_log (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp     TEXT NOT NULL,
                    error_type    TEXT,
                    error_msg     TEXT NOT NULL,
                    context       TEXT,
                    resolved      INTEGER DEFAULT 0,
                    resolution    TEXT
                );

                -- Full text search
                CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts
                    USING fts5(title, content, summary, tags, content=episodes, content_rowid=id);

                CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
                    INSERT INTO episodes_fts(rowid, title, content, summary, tags)
                    VALUES (new.id, new.title, new.content, new.summary, new.tags);
                END;

                CREATE INDEX IF NOT EXISTS idx_episodes_ts   ON episodes(timestamp DESC);
                CREATE INDEX IF NOT EXISTS idx_episodes_type ON episodes(episode_type);
                CREATE INDEX IF NOT EXISTS idx_episodes_flag ON episodes(flagged);
                CREATE INDEX IF NOT EXISTS idx_turns_episode ON conversation_turns(episode_id);
            """)
        logger.info("Episodic memory database initialized")

    # ── Store Episodes ────────────────────────────────────────────────────────
    def store_conversation(self, turns: list[dict],
                           summary: str = "", tags: list = None,
                           importance: float = 0.5) -> int:
        """Store a complete conversation episode."""
        if not turns:
            return 0

        first_user = next(
            (t["content"][:60] for t in turns if t["role"] == "user"), "Conversation"
        )
        title = first_user + ("..." if len(first_user) >= 60 else "")

        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO episodes
                   (timestamp, episode_type, title, content, summary, tags, importance)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(),
                    "conversation",
                    title,
                    json.dumps(turns),
                    summary,
                    json.dumps(tags or []),
                    importance,
                )
            )
            episode_id = cur.lastrowid

            # Store individual turns
            for turn in turns:
                conn.execute(
                    """INSERT INTO conversation_turns
                       (episode_id, timestamp, role, content, model)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        episode_id,
                        turn.get("timestamp", datetime.now().isoformat()),
                        turn["role"],
                        turn["content"],
                        turn.get("model"),
                    )
                )

        return episode_id

    def store_action(self, title: str, description: str,
                     outcome: str = "neutral", success: bool = True,
                     mode: str = "ASSISTANT", tags: list = None) -> int:
        """Store an autonomous action taken by AIOS."""
        importance = 0.7 if not success else 0.5
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO episodes
                   (timestamp, episode_type, title, content, outcome, mode, tags, importance)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(),
                    "action",
                    title,
                    description,
                    outcome,
                    mode,
                    json.dumps(tags or []),
                    importance,
                )
            )
        return cur.lastrowid

    def store_problem_solution(self, problem: str, solution: str,
                                success: bool = True, tags: list = None) -> int:
        """Store a problem → solution pair for future reference."""
        with self._conn() as conn:
            # Store as episode
            cur = conn.execute(
                """INSERT INTO episodes
                   (timestamp, episode_type, title, content, outcome, importance, tags)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(),
                    "problem_solution",
                    f"Solved: {problem[:60]}",
                    f"PROBLEM:\n{problem}\n\nSOLUTION:\n{solution}",
                    "positive" if success else "negative",
                    0.8,
                    json.dumps(tags or []),
                )
            )
            episode_id = cur.lastrowid

            # Also store in specialized table for fast lookup
            conn.execute(
                """INSERT INTO problem_solutions
                   (problem, solution, success, tags, episode_id)
                   VALUES (?, ?, ?, ?, ?)""",
                (problem, solution, int(success), json.dumps(tags or []), episode_id)
            )
        return episode_id

    def store_error(self, error_type: str, error_msg: str,
                    context: str = "", resolution: str = "") -> int:
        """Log a system error for learning."""
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO error_log
                   (timestamp, error_type, error_msg, context, resolved, resolution)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    datetime.now().isoformat(),
                    error_type,
                    error_msg,
                    context,
                    int(bool(resolution)),
                    resolution,
                )
            )
        return cur.lastrowid

    def flag_episode(self, episode_id: int, importance: float = 1.0):
        """Mark an episode as important — user wants AIOS to remember this."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE episodes SET flagged=1, importance=? WHERE id=?",
                (importance, episode_id)
            )
        logger.info(f"Episode {episode_id} flagged as important")

    # ── Retrieve Episodes ──────────────────────────────────────────────────────
    def recent(self, limit: int = 20, episode_type: str = None) -> list[dict]:
        with self._conn() as conn:
            if episode_type:
                rows = conn.execute(
                    "SELECT * FROM episodes WHERE episode_type=? ORDER BY timestamp DESC LIMIT ?",
                    (episode_type, limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM episodes ORDER BY timestamp DESC LIMIT ?",
                    (limit,)
                ).fetchall()
        return [dict(r) for r in rows]

    def flagged(self, limit: int = 50) -> list[dict]:
        """Get episodes the user explicitly flagged as important."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes WHERE flagged=1 ORDER BY importance DESC, timestamp DESC LIMIT ?",
                (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Full-text search across all episodes."""
        with self._conn() as conn:
            try:
                # Try FTS5 first
                rows = conn.execute(
                    """SELECT e.* FROM episodes e
                       JOIN episodes_fts fts ON e.id = fts.rowid
                       WHERE episodes_fts MATCH ?
                       ORDER BY rank LIMIT ?""",
                    (query, limit)
                ).fetchall()
            except Exception:
                # Fallback to LIKE
                rows = conn.execute(
                    """SELECT * FROM episodes
                       WHERE title LIKE ? OR content LIKE ? OR summary LIKE ?
                       ORDER BY timestamp DESC LIMIT ?""",
                    (f"%{query}%", f"%{query}%", f"%{query}%", limit)
                ).fetchall()
        return [dict(r) for r in rows]

    def find_similar_problems(self, problem: str, limit: int = 5) -> list[dict]:
        """Find previously solved similar problems."""
        # Extract key terms
        words = re.findall(r"\b\w{4,}\b", problem.lower())
        if not words:
            return []

        with self._conn() as conn:
            results = []
            for word in words[:5]:
                rows = conn.execute(
                    """SELECT * FROM problem_solutions
                       WHERE problem LIKE ? AND success=1
                       ORDER BY id DESC LIMIT ?""",
                    (f"%{word}%", limit)
                ).fetchall()
                results.extend(dict(r) for r in rows)

        # Deduplicate by id
        seen  = set()
        dedup = []
        for r in results:
            if r["id"] not in seen:
                seen.add(r["id"])
                dedup.append(r)
        return dedup[:limit]

    def this_week(self) -> list[dict]:
        week_ago = (datetime.now() - timedelta(days=7)).isoformat()
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes WHERE timestamp > ? ORDER BY timestamp DESC",
                (week_ago,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_conversation_turns(self, episode_id: int) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM conversation_turns WHERE episode_id=? ORDER BY timestamp",
                (episode_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Context for LLM ───────────────────────────────────────────────────────
    def relevant_context(self, query: str, limit: int = 5) -> str:
        """
        Find episodic memories relevant to a query
        and format them as LLM context.
        """
        episodes = self.search(query, limit=limit)
        problems = self.find_similar_problems(query, limit=3)

        lines = []

        if episodes:
            lines.append("Relevant past experiences:")
            for ep in episodes[:3]:
                ts      = ep["timestamp"][:10]
                title   = ep["title"]
                summary = ep.get("summary", "")[:100]
                lines.append(f"  [{ts}] {title}" + (f" — {summary}" if summary else ""))

        if problems:
            lines.append("\nSimilar problems solved before:")
            for p in problems[:2]:
                lines.append(f"  Problem: {p['problem'][:80]}")
                lines.append(f"  Solution: {p['solution'][:80]}")

        return "\n".join(lines) if lines else ""

    def stats(self) -> dict:
        with self._conn() as conn:
            total    = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
            by_type  = conn.execute(
                "SELECT episode_type, COUNT(*) n FROM episodes GROUP BY episode_type"
            ).fetchall()
            flagged  = conn.execute("SELECT COUNT(*) FROM episodes WHERE flagged=1").fetchone()[0]
            problems = conn.execute("SELECT COUNT(*) FROM problem_solutions WHERE success=1").fetchone()[0]
        return {
            "total_episodes":    total,
            "flagged_important": flagged,
            "problems_solved":   problems,
            "by_type": {r["episode_type"]: r["n"] for r in by_type},
        }
