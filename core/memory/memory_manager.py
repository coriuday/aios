#!/usr/bin/env python3
"""
AIOS Master Memory Manager
Unified interface to all memory subsystems:

  OwnerProfile   → who the owner is (identity, skills, goals, prefs)
  EpisodicMemory → what happened (conversations, events, actions)
  SemanticMemory → what is known (facts, concepts, knowledge)

Every AI interaction flows through here.
Every response becomes a memory.
Every pattern becomes knowledge.
Over time: AIOS knows you better than any app ever has.
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.memory.manager")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))

# Import subsystems
import sys
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from memory.owner.owner_profile        import OwnerProfile
from memory.episodic.episodic_memory   import EpisodicMemory
from memory.semantic.semantic_memory   import SemanticMemory


class MemoryManager:
    """
    The single entry point for all AIOS memory operations.
    Used by the daemon, autopilot, and AI shell.
    """

    def __init__(self, llm_client=None):
        self.llm      = llm_client
        self.owner    = OwnerProfile()
        self.episodic = EpisodicMemory()
        self.semantic = SemanticMemory()
        self._current_conversation: list[dict] = []
        self._session_start = datetime.now().isoformat()
        logger.info("Memory Manager initialized")

    # ── Conversation Flow ─────────────────────────────────────────────────────
    def on_user_message(self, content: str, context: dict = None):
        """
        Call this every time the user sends a message.
        Learns from the content and updates the owner profile.
        """
        turn = {
            "role":      "user",
            "content":   content,
            "timestamp": datetime.now().isoformat(),
        }
        self._current_conversation.append(turn)

        # Learn from this message
        self.owner.learn_from_interaction(content, "", context)
        self.owner.record_active_time()

        # Store as potential knowledge if it contains useful info
        if len(content) > 30:
            self._extract_knowledge_from_message(content, role="user")

    def on_ai_response(self, content: str, model: str = None):
        """
        Call this every time the AI responds.
        """
        turn = {
            "role":      "assistant",
            "content":   content,
            "timestamp": datetime.now().isoformat(),
            "model":     model,
        }
        self._current_conversation.append(turn)

        # Extract solutions if AI solved a problem
        if len(self._current_conversation) >= 2:
            last_user = self._current_conversation[-2]
            if last_user["role"] == "user":
                self._maybe_store_solution(last_user["content"], content)

    def end_conversation(self, importance: float = 0.5):
        """
        End current conversation — store it as an episode
        and extract semantic knowledge from it.
        """
        if len(self._current_conversation) < 2:
            self._current_conversation = []
            return

        turns    = self._current_conversation.copy()
        summary  = self._summarize_conversation_sync(turns)
        tags     = self._extract_tags(turns)

        # Store as episode
        episode_id = self.episodic.store_conversation(
            turns      = turns,
            summary    = summary,
            tags       = tags,
            importance = importance,
        )

        # Extract knowledge chunks
        self._extract_knowledge_from_conversation(turns, summary, tags)

        logger.info(
            f"Conversation stored: episode={episode_id}, "
            f"turns={len(turns)}, importance={importance}"
        )

        self._current_conversation = []

    def _summarize_conversation_sync(self, turns: list[dict]) -> str:
        """Quick synchronous summary (no LLM needed)."""
        if not turns:
            return ""
        first_user = next(
            (t["content"][:100] for t in turns if t["role"] == "user"), ""
        )
        last_ai = next(
            (t["content"][:100] for t in reversed(turns) if t["role"] == "assistant"), ""
        )
        return f"User asked about: {first_user}. AI responded: {last_ai}"

    def _extract_tags(self, turns: list[dict]) -> list[str]:
        """Extract topic tags from conversation."""
        import re
        all_text = " ".join(t["content"].lower() for t in turns)
        tag_keywords = {
            "python": "python", "javascript": "javascript", "bash": "bash",
            "docker": "docker", "git": "git", "linux": "linux",
            "ai": "ai", "machine learning": "ml", "database": "database",
            "error": "debugging", "bug": "debugging", "fix": "debugging",
            "install": "installation", "config": "configuration",
        }
        tags = []
        for kw, tag in tag_keywords.items():
            if kw in all_text and tag not in tags:
                tags.append(tag)
        return tags[:8]

    def _maybe_store_solution(self, problem: str, solution: str):
        """If the AI just solved a problem, store the problem→solution pair."""
        problem_indicators = [
            "error", "not working", "fails", "broken", "help me",
            "how do i", "how to", "why is", "fix", "debug",
        ]
        if any(ind in problem.lower() for ind in problem_indicators):
            if len(solution) > 50:
                self.episodic.store_problem_solution(
                    problem  = problem[:500],
                    solution = solution[:500],
                    success  = True,
                    tags     = self._extract_tags([
                        {"content": problem}, {"content": solution}
                    ]),
                )

    def _extract_knowledge_from_message(self, content: str, role: str = "user"):
        """Extract any standalone knowledge from a message."""
        # Store significant user statements as knowledge
        if role == "user" and len(content) > 50:
            # Check if it's an informational statement
            info_signals = ["i use ", "i work with ", "i prefer ", "i always ", "my project"]
            if any(sig in content.lower() for sig in info_signals):
                self.semantic.store(
                    content    = content,
                    source     = "user_stated",
                    chunk_type = "preference",
                    importance = 0.7,
                )

    def _extract_knowledge_from_conversation(self, turns: list[dict],
                                              summary: str, tags: list[str]):
        """Extract reusable knowledge from a completed conversation."""
        # Store summary as semantic knowledge
        if summary:
            self.semantic.store(
                content    = summary,
                source     = "conversation",
                chunk_type = "fact",
                tags       = tags,
                importance = 0.5,
            )

        # Extract code blocks as skills
        import re
        for turn in turns:
            if turn["role"] == "assistant":
                code_blocks = re.findall(r"```(?:\w+)?\n(.+?)\n```", turn["content"], re.DOTALL)
                for block in code_blocks[:2]:
                    if len(block) > 20:
                        self.semantic.store(
                            content    = block,
                            summary    = f"Code from: {summary[:60]}",
                            source     = "ai_generated",
                            chunk_type = "code",
                            tags       = tags,
                            importance = 0.6,
                        )

    # ── Autonomous Action Memory ───────────────────────────────────────────────
    def record_autonomous_action(self, title: str, description: str,
                                  result: str, success: bool, mode: str):
        """Record an action taken by the autonomous agent."""
        outcome = "positive" if success else "negative"
        episode_id = self.episodic.store_action(
            title       = title,
            description = description + "\n\nResult:\n" + result,
            outcome     = outcome,
            success     = success,
            mode        = mode,
            tags        = ["autonomous", "action"],
        )

        # Store outcome as knowledge
        self.semantic.store(
            content    = f"Action: {title}\nResult: {result[:200]}",
            source     = "autonomous",
            chunk_type = "action_outcome",
            importance = 0.6 if success else 0.8,  # failures are more important to remember
            tags       = ["autonomous", "action", "success" if success else "failure"],
        )

        logger.debug(f"Autonomous action recorded: {title} ({'✅' if success else '❌'})")
        return episode_id

    # ── Rich Context Generation ────────────────────────────────────────────────
    def build_system_prompt(self, query: str = "") -> str:
        """
        Build a complete, rich system prompt for the LLM
        incorporating everything AIOS knows about the owner.
        """
        parts = [
            "You are AIOS — an AI deeply integrated with the owner's system.",
            "You know the owner well. Use that knowledge to be more helpful.",
            "",
            self.owner.to_system_prompt(),
        ]

        # Add relevant episodic context
        if query:
            episodic_ctx = self.episodic.relevant_context(query, limit=3)
            if episodic_ctx:
                parts.append("\n" + episodic_ctx)

        # Add relevant semantic knowledge
        if query:
            semantic_ctx = self.semantic.context_for_query(query, limit=4)
            if semantic_ctx:
                parts.append("\n" + semantic_ctx)

        # Add flagged important memories
        flagged = self.episodic.flagged(limit=3)
        if flagged:
            parts.append("\nOwner marked as important:")
            for ep in flagged:
                parts.append(f"  - {ep['title']}: {ep.get('summary','')[:80]}")

        return "\n".join(parts)

    # ── LLM-Powered Deep Analysis ─────────────────────────────────────────────
    async def deep_extract_from_conversation(self, turns: list[dict]) -> dict:
        """
        Use LLM to deeply analyze a conversation and extract:
        - New facts about the owner
        - New knowledge to store
        - Relationship updates
        """
        if not self.llm or len(turns) < 2:
            return {}

        conversation_text = "\n".join(
            f"{t['role'].upper()}: {t['content'][:200]}"
            for t in turns[-10:]
        )

        try:
            result = await self.llm.generate(
                prompt=(
                    f"Analyze this conversation and extract structured information.\n\n"
                    f"{conversation_text}\n\n"
                    "Return JSON with these fields (use null for unknown):\n"
                    "{\n"
                    '  "owner_name": null,\n'
                    '  "owner_role": null,\n'
                    '  "languages_mentioned": [],\n'
                    '  "tools_mentioned": [],\n'
                    '  "goals_mentioned": [],\n'
                    '  "problems_solved": [],\n'
                    '  "key_facts": [],\n'
                    '  "conversation_summary": ""\n'
                    "}\n"
                    "Return ONLY valid JSON, no other text."
                ),
                system=(
                    "You extract structured information from conversations. "
                    "Return only valid JSON."
                ),
            )

            # Parse JSON (strip markdown fences if present)
            import re
            clean = re.sub(r"```json|```", "", result).strip()
            data  = json.loads(clean)

            # Apply extracted facts to owner profile
            if data.get("owner_name"):
                self.owner.record_fact("identity", "name", data["owner_name"],
                                       confidence=0.95, source="llm_extracted")
            if data.get("owner_role"):
                self.owner.record_fact("work", "role", data["owner_role"],
                                       confidence=0.85, source="llm_extracted")
            for lang in data.get("languages_mentioned", []):
                self.owner.record_fact("work", "languages", lang,
                                       confidence=0.8, source="llm_extracted")
            for tool in data.get("tools_mentioned", []):
                self.owner.record_fact("work", "tools", tool,
                                       confidence=0.75, source="llm_extracted")
            for goal in data.get("goals_mentioned", []):
                self.owner.record_fact("goals", "short_term", goal,
                                       confidence=0.8, source="llm_extracted")

            # Store key facts as semantic knowledge
            for fact in data.get("key_facts", []):
                self.semantic.store(
                    content    = fact,
                    source     = "llm_extracted",
                    chunk_type = "fact",
                    importance = 0.7,
                )

            return data

        except Exception as e:
            logger.warning(f"Deep extraction failed: {e}")
            return {}

    async def nightly_consolidation(self):
        """
        Run nightly to consolidate the day's learnings.
        Extracts insights from the day's episodes using LLM.
        """
        logger.info("Running nightly memory consolidation...")

        # Get today's conversations
        today_episodes = [
            ep for ep in self.episodic.this_week()
            if ep["episode_type"] == "conversation"
            and ep["timestamp"][:10] == datetime.now().strftime("%Y-%m-%d")
        ]

        if not today_episodes or not self.llm:
            return

        # Build summary of today
        summaries = [ep.get("summary", ep["title"]) for ep in today_episodes[:10]]
        day_text  = "\n".join(f"- {s}" for s in summaries)

        try:
            insights = await self.llm.generate(
                prompt=(
                    f"Based on today's activities:\n{day_text}\n\n"
                    "Extract 3-5 insights about:\n"
                    "1. What the owner worked on\n"
                    "2. What they struggled with\n"
                    "3. What they accomplished\n"
                    "4. Any patterns in their work\n"
                    "Be specific and concise."
                ),
                system="You analyze a developer's daily work log and extract insights.",
            )

            # Store insights
            self.semantic.store(
                content    = insights,
                summary    = f"Daily insights for {datetime.now().strftime('%Y-%m-%d')}",
                source     = "nightly_consolidation",
                chunk_type = "insight",
                importance = 0.8,
                tags       = ["daily_summary", "insights"],
            )
            logger.info("Nightly consolidation complete")
        except Exception as e:
            logger.warning(f"Nightly consolidation failed: {e}")

    # ── User-Facing Memory Operations ──────────────────────────────────────────
    def remember(self, content: str, importance: float = 0.9):
        """
        Explicitly remember something (called via 'remember this' command).
        Highest priority memory — user explicitly wants this stored.
        """
        # Store in semantic memory
        kid = self.semantic.store(
            content    = content,
            source     = "user_explicit",
            chunk_type = "user_note",
            importance = importance,
            tags       = ["remember", "explicit"],
        )

        # Also store as flagged episode
        episode_id = self.episodic.store_action(
            title       = f"Remember: {content[:50]}",
            description = content,
            outcome     = "positive",
            tags        = ["remember", "explicit"],
        )
        self.episodic.flag_episode(episode_id, importance)

        logger.info(f"Explicitly remembered: {content[:60]}")
        return episode_id

    def forget(self, query: str):
        """Mark memories matching a query as low importance (soft delete)."""
        results = self.semantic.search(query, limit=10)
        with self.semantic._conn() as conn:
            for r in results:
                conn.execute(
                    "UPDATE knowledge SET importance=0.01 WHERE id=?",
                    (r["id"],)
                )
        logger.info(f"Soft-forgot: {query} ({len(results)} chunks)")
        return len(results)

    # ── Status ────────────────────────────────────────────────────────────────
    def status(self) -> dict:
        return {
            "owner_profile":    self.owner.summary(),
            "episodic_memory":  self.episodic.stats(),
            "semantic_memory":  self.semantic.stats(),
            "session_start":    self._session_start,
            "current_conv_len": len(self._current_conversation),
        }
