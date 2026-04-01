#!/usr/bin/env python3
"""
AIOS Owner Profile
The AI's evolving understanding of who its owner is.

Builds over time from:
  - Observed behavior (what they do, when, how)
  - Explicit statements ("I prefer...", "I work in...")
  - Inferred patterns (schedule, tools, interests, goals)
  - Emotional signals (frustration, satisfaction, enthusiasm)
  - Work context (projects, languages, colleagues)

This is the heart of AIOS personalization.
Everything the AI knows about you lives here.
"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("aios.memory.owner")

AIOS_DIR     = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
OWNER_DIR    = AIOS_DIR / "memory" / "owner"
PROFILE_FILE = OWNER_DIR / "profile.json"
FACTS_FILE   = OWNER_DIR / "facts.jsonl"
INSIGHTS_FILE= OWNER_DIR / "insights.jsonl"


class OwnerFact:
    """A single verified fact about the owner."""
    def __init__(self, category: str, key: str, value: Any,
                 confidence: float = 0.8, source: str = "observed",
                 evidence: str = ""):
        self.category   = category    # identity/work/schedule/preferences/skills/goals
        self.key        = key
        self.value      = value
        self.confidence = confidence  # 0.0-1.0
        self.source     = source      # observed/stated/inferred
        self.evidence   = evidence    # what led to this fact
        self.timestamp  = datetime.now().isoformat()
        self.confirmed  = False       # has user confirmed this?
        self.update_count = 1

    def to_dict(self) -> dict:
        return {
            "category":     self.category,
            "key":          self.key,
            "value":        self.value,
            "confidence":   round(self.confidence, 2),
            "source":       self.source,
            "evidence":     self.evidence[:200],
            "timestamp":    self.timestamp,
            "confirmed":    self.confirmed,
            "update_count": self.update_count,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "OwnerFact":
        f = cls(
            category   = d["category"],
            key        = d["key"],
            value      = d["value"],
            confidence = d.get("confidence", 0.8),
            source     = d.get("source", "observed"),
            evidence   = d.get("evidence", ""),
        )
        f.timestamp    = d.get("timestamp", f.timestamp)
        f.confirmed    = d.get("confirmed", False)
        f.update_count = d.get("update_count", 1)
        return f


class OwnerProfile:
    """
    The AI's comprehensive, evolving model of its owner.
    Persisted to disk and updated continuously.
    """

    DEFAULT_PROFILE = {
        # ── Identity ──────────────────────────────────────────────────────────
        "identity": {
            "name":          None,
            "timezone":      None,
            "language":      "en",
            "location":      None,
        },
        # ── Work ──────────────────────────────────────────────────────────────
        "work": {
            "role":              None,     # "full stack developer"
            "domain":            None,     # "web", "AI", "systems"
            "languages":         [],       # ["Python", "JavaScript"]
            "tools":             [],       # ["git", "docker", "neovim"]
            "current_projects":  [],
            "employers":         [],
            "experience_level":  None,     # junior/mid/senior
        },
        # ── Schedule ──────────────────────────────────────────────────────────
        "schedule": {
            "work_start_hour":   9,
            "work_end_hour":     18,
            "work_days":         [0,1,2,3,4],   # Mon-Fri
            "peak_focus_hours":  [],
            "break_patterns":    [],
            "sleep_start_hour":  23,
            "sleep_end_hour":    7,
        },
        # ── Preferences ───────────────────────────────────────────────────────
        "preferences": {
            "notification_verbosity": "concise",  # silent/concise/detailed
            "ai_proactivity":         "medium",   # low/medium/high
            "explanation_depth":      "medium",   # brief/medium/detailed
            "code_style":             None,       # "clean", "commented", etc
            "editor":                 "neovim",
            "shell":                  "zsh",
            "browser":                "firefox",
            "music_while_working":    None,
            "dark_mode":              True,
        },
        # ── Skills ────────────────────────────────────────────────────────────
        "skills": {
            "strong":    [],    # things they're confident in
            "learning":  [],    # things they're actively learning
            "weak":      [],    # things they struggle with
            "interests": [],    # topics they're curious about
        },
        # ── Goals ─────────────────────────────────────────────────────────────
        "goals": {
            "short_term":   [],
            "long_term":    [],
            "current_focus": None,
        },
        # ── Communication ─────────────────────────────────────────────────────
        "communication": {
            "preferred_tone":    "direct",    # direct/friendly/formal
            "humor_ok":          True,
            "profanity_ok":      False,
            "preferred_length":  "medium",    # brief/medium/detailed
        },
        # ── Emotional patterns ────────────────────────────────────────────────
        "emotional": {
            "frustration_triggers": [],
            "motivation_patterns":  [],
            "stress_indicators":    [],
        },
        # ── Meta ──────────────────────────────────────────────────────────────
        "meta": {
            "profile_version":  1,
            "created_at":       datetime.now().isoformat(),
            "last_updated":     datetime.now().isoformat(),
            "total_interactions": 0,
            "confidence_score": 0.1,   # overall profile confidence (grows over time)
        },
    }

    def __init__(self):
        OWNER_DIR.mkdir(parents=True, exist_ok=True)
        self._profile = self._load_profile()
        self._facts:  list[OwnerFact] = self._load_facts()

    def _load_profile(self) -> dict:
        if PROFILE_FILE.exists():
            try:
                return json.loads(PROFILE_FILE.read_text())
            except Exception as e:
                logger.warning(f"Profile load error: {e}")
        # Deep copy default
        return json.loads(json.dumps(self.DEFAULT_PROFILE))

    def _load_facts(self) -> list[OwnerFact]:
        if not FACTS_FILE.exists():
            return []
        facts = []
        try:
            for line in FACTS_FILE.read_text().strip().split("\n"):
                if line.strip():
                    facts.append(OwnerFact.from_dict(json.loads(line)))
        except Exception as e:
            logger.warning(f"Facts load error: {e}")
        return facts

    def save(self):
        self._profile["meta"]["last_updated"] = datetime.now().isoformat()
        PROFILE_FILE.write_text(json.dumps(self._profile, indent=2))

    def _append_fact(self, fact: OwnerFact):
        with open(FACTS_FILE, "a") as f:
            f.write(json.dumps(fact.to_dict()) + "\n")

    # ── Fact Recording ─────────────────────────────────────────────────────────
    def record_fact(self, category: str, key: str, value: Any,
                    confidence: float = 0.8, source: str = "observed",
                    evidence: str = ""):
        """Record a new fact about the owner."""
        # Update in-memory profile
        if category in self._profile and key in self._profile[category]:
            existing = self._profile[category][key]
            if isinstance(existing, list):
                if value not in existing:
                    existing.append(value)
                    logger.debug(f"Profile list updated: {category}.{key} += {value}")
            else:
                self._profile[category][key] = value
                logger.debug(f"Profile updated: {category}.{key} = {value}")

        # Create and store fact
        fact = OwnerFact(category, key, value, confidence, source, evidence)
        self._facts.append(fact)
        self._append_fact(fact)

        # Update confidence score
        self._update_confidence()
        self.save()

    def confirm_fact(self, category: str, key: str):
        """Mark a fact as confirmed by the user."""
        for fact in self._facts:
            if fact.category == category and fact.key == key:
                fact.confirmed  = True
                fact.confidence = min(1.0, fact.confidence + 0.2)
        self._update_confidence()
        self.save()

    def _update_confidence(self):
        """Recalculate overall profile confidence."""
        if not self._facts:
            return
        total_interactions = self._profile["meta"].get("total_interactions", 0)
        # More interactions + more confirmed facts = higher confidence
        confirmed = sum(1 for f in self._facts if f.confirmed)
        base = min(0.9, total_interactions / 500)    # grows to 0.9 over 500 interactions
        bonus = min(0.1, confirmed * 0.01)           # up to 0.1 from confirmations
        self._profile["meta"]["confidence_score"] = round(base + bonus, 3)

    # ── Pattern Learning from Interactions ────────────────────────────────────
    def learn_from_interaction(self, user_text: str, ai_response: str,
                                context: dict = None):
        """
        Extract facts from a conversation.
        Called after every user interaction.
        """
        self._profile["meta"]["total_interactions"] += 1
        text_lower = user_text.lower()

        # ── Name detection ────────────────────────────────────────────────────
        name_patterns = [
            r"(?:my name is|i am|i'm|call me)\s+([A-Z][a-z]+)",
            r"^([A-Z][a-z]+)\s+here",
        ]
        for pattern in name_patterns:
            match = re.search(pattern, user_text, re.IGNORECASE)
            if match and not self._profile["identity"]["name"]:
                self.record_fact("identity", "name", match.group(1),
                                 confidence=0.9, source="stated",
                                 evidence=user_text[:100])
                break

        # ── Programming language detection ────────────────────────────────────
        lang_keywords = {
            "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript",
            "rust": "Rust", "go": "Go", "java": "Java", "c++": "C++",
            "ruby": "Ruby", "php": "PHP", "swift": "Swift", "kotlin": "Kotlin",
            "bash": "Bash", "sql": "SQL", "html": "HTML", "css": "CSS",
        }
        for kw, lang in lang_keywords.items():
            if kw in text_lower and lang not in self._profile["work"]["languages"]:
                self.record_fact("work", "languages", lang,
                                 confidence=0.7, source="observed",
                                 evidence=f"Mentioned {lang} in query")

        # ── Tool detection ────────────────────────────────────────────────────
        tool_keywords = [
            "docker", "kubernetes", "git", "github", "gitlab", "vim", "neovim",
            "vscode", "postgres", "mysql", "mongodb", "redis", "aws", "gcp",
            "azure", "terraform", "ansible", "nginx", "react", "vue", "nextjs",
            "fastapi", "django", "flask", "node", "bun", "deno",
        ]
        for tool in tool_keywords:
            if tool in text_lower and tool not in self._profile["work"]["tools"]:
                self.record_fact("work", "tools", tool,
                                 confidence=0.65, source="observed",
                                 evidence=f"Referenced {tool}")

        # ── Preference detection ──────────────────────────────────────────────
        pref_patterns = [
            (r"i prefer (.+?) (?:over|instead)", "preferences", "stated_preference"),
            (r"i (?:always|usually|typically) use (.+)", "preferences", "habit"),
            (r"i (?:hate|dislike|don't like) (.+)", "preferences", "dislike"),
            (r"i (?:love|prefer|like) (.+)", "preferences", "like"),
            (r"keep it (?:short|brief|concise)", "communication", "preferred_length"),
            (r"(?:more detail|explain more|be thorough)", "communication", "preferred_length"),
        ]
        for pattern, category, key in pref_patterns:
            match = re.search(pattern, text_lower)
            if match:
                self.record_fact(category, key, match.group(0),
                                 confidence=0.8, source="stated",
                                 evidence=user_text[:100])

        # ── Frustration detection ─────────────────────────────────────────────
        frustration_signals = [
            "that's wrong", "no that's not", "wrong", "incorrect",
            "i said", "not what i wanted", "ugh", "damn",
        ]
        if any(s in text_lower for s in frustration_signals):
            self._profile["emotional"].setdefault("frustration_triggers", [])
            # Log context of frustration
            self.record_fact("emotional", "frustration_context",
                             user_text[:100], confidence=0.6,
                             source="observed",
                             evidence="Frustration signal detected")

        # ── Goal detection ────────────────────────────────────────────────────
        goal_patterns = [
            r"i(?:'m| am) (?:trying to|working on|building|creating) (.+)",
            r"i want to (?:learn|build|create|make) (.+)",
            r"my goal is to (.+)",
        ]
        for pattern in goal_patterns:
            match = re.search(pattern, text_lower)
            if match:
                goal = match.group(1)[:80]
                if goal not in self._profile["goals"]["short_term"]:
                    self.record_fact("goals", "short_term", goal,
                                     confidence=0.85, source="stated",
                                     evidence=user_text[:100])

        # ── Skill level detection ─────────────────────────────────────────────
        skill_patterns = [
            (r"i(?:'m a | am a )(?:senior|experienced|expert) (.+?) developer", "strong", 0.9),
            (r"i(?:'m a | am a )(?:junior|new|beginner|learning) (.+?) developer", "learning", 0.9),
            (r"i(?:'m| am) (?:learning|studying|picking up) (.+)", "learning", 0.8),
            (r"i(?:'m| am) good at (.+)", "strong", 0.85),
            (r"i struggle with (.+)", "weak", 0.85),
        ]
        for pattern, skill_type, conf in skill_patterns:
            match = re.search(pattern, text_lower)
            if match:
                skill = match.group(1)[:50]
                self.record_fact("skills", skill_type, skill,
                                 confidence=conf, source="stated",
                                 evidence=user_text[:100])

        self.save()

    # ── Schedule Learning ──────────────────────────────────────────────────────
    def record_active_time(self):
        """Record that owner was active right now — builds schedule model."""
        now     = datetime.now()
        hour    = now.hour
        weekday = now.weekday()

        # Update work hours based on activity
        work_start = self._profile["schedule"]["work_start_hour"]
        work_end   = self._profile["schedule"]["work_end_hour"]

        if 5 <= hour <= 23:
            # Nudge work hours toward observed activity
            if hour < work_start and hour >= 5:
                self._profile["schedule"]["work_start_hour"] = max(5, work_start - 1)
            if hour > work_end and hour <= 23:
                self._profile["schedule"]["work_end_hour"]   = min(23, work_end + 1)

        if weekday not in self._profile["schedule"]["work_days"] and weekday < 5:
            self._profile["schedule"]["work_days"].append(weekday)

        self.save()

    # ── Profile Access ────────────────────────────────────────────────────────
    def get(self, category: str, key: str, default=None):
        return self._profile.get(category, {}).get(key, default)

    def get_section(self, category: str) -> dict:
        return self._profile.get(category, {})

    def high_confidence_facts(self, min_confidence: float = 0.75) -> list[OwnerFact]:
        return [f for f in self._facts if f.confidence >= min_confidence]

    def facts_by_category(self, category: str) -> list[OwnerFact]:
        return [f for f in self._facts if f.category == category]

    def overall_confidence(self) -> float:
        return self._profile["meta"].get("confidence_score", 0.0)

    def total_interactions(self) -> int:
        return self._profile["meta"].get("total_interactions", 0)

    # ── Context Generation ────────────────────────────────────────────────────
    def to_system_prompt(self) -> str:
        """
        Generate a rich system prompt section from the owner profile.
        Used to personalize every AI interaction.
        """
        p    = self._profile
        conf = self.overall_confidence()
        lines = [f"=== Owner Profile (confidence: {conf:.0%}) ==="]

        # Identity
        name = p["identity"].get("name")
        if name:
            lines.append(f"Owner name: {name}")

        # Work
        work = p["work"]
        if work.get("role"):
            lines.append(f"Role: {work['role']}")
        if work.get("languages"):
            lines.append(f"Languages: {', '.join(work['languages'][:5])}")
        if work.get("tools"):
            lines.append(f"Tools: {', '.join(work['tools'][:8])}")
        if work.get("current_projects"):
            lines.append(f"Current projects: {', '.join(work['current_projects'][:3])}")

        # Schedule
        sched = p["schedule"]
        lines.append(
            f"Work hours: {sched['work_start_hour']}:00–{sched['work_end_hour']}:00"
        )

        # Preferences
        prefs = p["preferences"]
        lines.append(f"Notification style: {prefs.get('notification_verbosity','concise')}")
        lines.append(f"AI proactivity: {prefs.get('ai_proactivity','medium')}")
        lines.append(f"Response depth: {prefs.get('explanation_depth','medium')}")

        # Communication
        comm = p["communication"]
        lines.append(
            f"Communication: {comm.get('preferred_tone','direct')} tone, "
            f"{comm.get('preferred_length','medium')} length"
        )

        # Skills
        skills = p["skills"]
        if skills.get("strong"):
            lines.append(f"Strong in: {', '.join(skills['strong'][:5])}")
        if skills.get("learning"):
            lines.append(f"Currently learning: {', '.join(skills['learning'][:3])}")

        # Goals
        goals = p["goals"]
        if goals.get("current_focus"):
            lines.append(f"Current focus: {goals['current_focus']}")
        if goals.get("short_term"):
            lines.append(f"Goals: {', '.join(goals['short_term'][:3])}")

        lines.append("=" * 40)
        return "\n".join(lines)

    def summary(self) -> dict:
        """Human-readable summary for display."""
        p = self._profile
        return {
            "name":           p["identity"].get("name", "Unknown"),
            "role":           p["work"].get("role", "Unknown"),
            "languages":      p["work"].get("languages", []),
            "tools":          p["work"].get("tools", []),
            "confidence":     f"{self.overall_confidence():.0%}",
            "interactions":   self.total_interactions(),
            "facts_recorded": len(self._facts),
            "work_hours":     f"{p['schedule']['work_start_hour']}:00–{p['schedule']['work_end_hour']}:00",
            "goals":          p["goals"].get("short_term", [])[:3],
        }
