#!/usr/bin/env python3
"""
AIOS Autopilot — Learning Engine
Self-improvement loop: records outcomes, extracts patterns,
builds a personal model of the user over time.

What it learns:
  - Which actions succeed/fail and why
  - User's schedule and activity patterns
  - Preferred tools and workflows
  - Common tasks and how to do them better
  - What the user cares about
"""

import asyncio
import json
import logging
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("aios.autopilot.learning")

AIOS_DIR      = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
LEARNING_DIR  = AIOS_DIR / "learning"
PATTERNS_FILE = LEARNING_DIR / "patterns.json"
PREFS_FILE    = LEARNING_DIR / "preferences.json"
SCHEDULE_FILE = LEARNING_DIR / "schedule.json"


class ActionOutcome:
    """Records what happened when the agent took an action."""
    def __init__(self, goal_id: str, goal_title: str,
                 action: str, result: str,
                 success: bool, duration_sec: float,
                 mode: str, context: dict = None):
        self.goal_id      = goal_id
        self.goal_title   = goal_title
        self.action       = action
        self.result       = result
        self.success      = success
        self.duration_sec = duration_sec
        self.mode         = mode
        self.context      = context or {}
        self.timestamp    = datetime.now().isoformat()


class UserPreferenceModel:
    """
    Builds and maintains a model of the user's preferences
    from observed behavior and feedback.
    """

    def __init__(self):
        self.prefs: dict = self._load()

    def _load(self) -> dict:
        if PREFS_FILE.exists():
            try:
                return json.loads(PREFS_FILE.read_text())
            except Exception:
                pass
        return {
            "notification_style": "concise",   # concise / detailed / silent
            "autonomous_trust":   0.5,          # 0-1: how much to trust AI alone
            "active_hours":       {"start": 9, "end": 22},
            "preferred_tools":    [],
            "disliked_behaviors": [],
            "custom_rules":       [],
            "feedback_history":   [],
        }

    def save(self):
        LEARNING_DIR.mkdir(parents=True, exist_ok=True)
        PREFS_FILE.write_text(json.dumps(self.prefs, indent=2))

    def update_trust(self, delta: float):
        """Increase or decrease autonomous trust based on feedback."""
        current = self.prefs.get("autonomous_trust", 0.5)
        self.prefs["autonomous_trust"] = max(0.1, min(0.95, current + delta))
        self.save()

    def record_feedback(self, goal_title: str, positive: bool, note: str = ""):
        feedback = {
            "timestamp":  datetime.now().isoformat(),
            "goal":       goal_title,
            "positive":   positive,
            "note":       note,
        }
        self.prefs.setdefault("feedback_history", []).append(feedback)
        # Adjust trust
        self.update_trust(0.02 if positive else -0.05)
        self.save()
        logger.info(f"Feedback recorded: {'👍' if positive else '👎'} {goal_title}")

    def add_rule(self, rule: str):
        """User adds a custom rule for the agent to follow."""
        self.prefs.setdefault("custom_rules", []).append({
            "rule":      rule,
            "added_at":  datetime.now().isoformat(),
            "active":    True,
        })
        self.save()
        logger.info(f"Custom rule added: {rule}")

    def get_rules(self) -> list[str]:
        return [
            r["rule"] for r in self.prefs.get("custom_rules", [])
            if r.get("active", True)
        ]

    def to_prompt_context(self) -> str:
        """Format preferences as LLM system context."""
        lines = [
            "User preferences:",
            f"  Notification style: {self.prefs.get('notification_style','concise')}",
            f"  Autonomous trust level: {self.prefs.get('autonomous_trust',0.5):.0%}",
        ]
        rules = self.get_rules()
        if rules:
            lines.append("  Custom rules:")
            for r in rules:
                lines.append(f"    - {r}")
        dislikes = self.prefs.get("disliked_behaviors", [])
        if dislikes:
            lines.append(f"  Avoid: {', '.join(dislikes)}")
        return "\n".join(lines)


class ActivityPatternTracker:
    """
    Tracks when the user is active to build a schedule model.
    Answers: "what time does the user usually work?"
    """

    def __init__(self):
        self.patterns: dict = self._load()

    def _load(self) -> dict:
        if SCHEDULE_FILE.exists():
            try:
                return json.loads(SCHEDULE_FILE.read_text())
            except Exception:
                pass
        return {
            "hourly_activity": [0] * 24,    # count of active minutes per hour
            "daily_activity":  [0] * 7,     # count per weekday
            "total_days":      0,
            "avg_session_min": 0,
        }

    def save(self):
        LEARNING_DIR.mkdir(parents=True, exist_ok=True)
        SCHEDULE_FILE.write_text(json.dumps(self.patterns, indent=2))

    def record_activity(self, hour: int, weekday: int):
        self.patterns["hourly_activity"][hour] += 1
        self.patterns["daily_activity"][weekday] += 1

    def is_likely_active(self, hour: int = None, weekday: int = None) -> float:
        """Returns probability (0-1) that user is active at given time."""
        now      = datetime.now()
        hour     = hour     if hour     is not None else now.hour
        weekday  = weekday  if weekday  is not None else now.weekday()

        hourly  = self.patterns["hourly_activity"]
        daily   = self.patterns["daily_activity"]

        max_h   = max(hourly) or 1
        max_d   = max(daily)  or 1

        p_hour  = hourly[hour]  / max_h
        p_day   = daily[weekday] / max_d

        return round((p_hour * 0.6 + p_day * 0.4), 2)

    def best_autonomous_window(self) -> tuple[int, int]:
        """Find the best hours for autonomous operation (lowest activity)."""
        hourly = self.patterns["hourly_activity"]
        max_h  = max(hourly) or 1
        # Find 4-hour window with lowest activity
        best_start = 2  # default: 2am
        best_score = float("inf")
        for start in range(0, 24, 1):
            window = [hourly[(start + i) % 24] for i in range(4)]
            score  = sum(window) / max_h
            if score < best_score:
                best_score = score
                best_start = start
        return best_start, (best_start + 4) % 24

    def to_prompt_context(self) -> str:
        peak_hours = sorted(
            range(24),
            key=lambda h: self.patterns["hourly_activity"][h],
            reverse=True
        )[:3]
        best_auto_start, best_auto_end = self.best_autonomous_window()
        days = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
        peak_days = sorted(
            range(7),
            key=lambda d: self.patterns["daily_activity"][d],
            reverse=True
        )[:3]
        return (
            f"User activity patterns:\n"
            f"  Peak hours: {', '.join(f'{h}:00' for h in peak_hours)}\n"
            f"  Peak days: {', '.join(days[d] for d in peak_days)}\n"
            f"  Best autonomous window: {best_auto_start}:00–{best_auto_end}:00"
        )


class LearningEngine:
    """
    Main learning engine — orchestrates outcome recording,
    pattern extraction, and personal model updates.
    """

    def __init__(self, llm_client=None):
        self.llm         = llm_client
        self.preferences = UserPreferenceModel()
        self.patterns    = ActivityPatternTracker()
        self._outcomes:  list[ActionOutcome] = []
        self._running    = False
        LEARNING_DIR.mkdir(parents=True, exist_ok=True)

    async def start(self):
        self._running = True
        asyncio.create_task(self._nightly_extraction_loop())
        logger.info("Learning engine started")

    def record_outcome(self, outcome: ActionOutcome):
        """Record what happened after an action."""
        self._outcomes.append(outcome)
        if len(self._outcomes) > 1000:
            self._outcomes = self._outcomes[-1000:]

        # Adjust trust based on success rate
        recent = self._outcomes[-20:]
        if len(recent) >= 5:
            success_rate = sum(1 for o in recent if o.success) / len(recent)
            current_trust = self.preferences.prefs.get("autonomous_trust", 0.5)
            if success_rate > 0.85 and current_trust < 0.8:
                self.preferences.update_trust(0.01)
            elif success_rate < 0.5 and current_trust > 0.3:
                self.preferences.update_trust(-0.03)

        logger.debug(
            f"Outcome recorded: {'✅' if outcome.success else '❌'} "
            f"{outcome.goal_title} ({outcome.duration_sec:.1f}s)"
        )

    def record_presence(self, hour: int, weekday: int):
        """Record that the user was active at this time."""
        self.patterns.record_activity(hour, weekday)

    def record_feedback(self, goal_title: str, positive: bool, note: str = ""):
        """Record explicit user feedback about an action."""
        self.preferences.record_feedback(goal_title, positive, note)

    def add_rule(self, rule: str):
        """Add a user-defined rule for autonomous behavior."""
        self.preferences.add_rule(rule)

    async def _nightly_extraction_loop(self):
        """Run pattern extraction nightly."""
        while self._running:
            now = datetime.now()
            # Run at 4am
            target = now.replace(hour=4, minute=0, second=0, microsecond=0)
            if now >= target:
                target += timedelta(days=1)
            wait = (target - now).total_seconds()
            await asyncio.sleep(min(wait, 3600))  # Check at most every hour

            if datetime.now().hour == 4:
                await self._extract_patterns()

    async def _extract_patterns(self):
        """
        Use LLM to extract insights from recent outcomes.
        Runs when human is absent (overnight).
        """
        if not self._outcomes:
            return

        logger.info("Running nightly pattern extraction...")

        recent = self._outcomes[-50:]
        summary = []
        for o in recent:
            summary.append(
                f"{'✅' if o.success else '❌'} [{o.mode}] {o.goal_title}: "
                f"{o.result[:100] if o.result else 'no result'}"
            )

        if self.llm:
            try:
                insights = await self.llm.generate(
                    prompt=(
                        f"Analyze these recent AIOS agent outcomes and extract "
                        f"3-5 concise insights about what works, what fails, "
                        f"and how to improve:\n\n" + "\n".join(summary)
                    ),
                    system=(
                        "You are analyzing an AI agent's performance log. "
                        "Be specific and actionable. Focus on patterns."
                    ),
                )
                self._save_insights(insights)
                logger.info("Pattern extraction complete")
            except Exception as e:
                logger.warning(f"Pattern extraction failed: {e}")

        # Save patterns
        self.patterns.save()

    def _save_insights(self, insights: str):
        path = LEARNING_DIR / "insights.jsonl"
        with open(path, "a") as f:
            f.write(json.dumps({
                "timestamp": datetime.now().isoformat(),
                "insights":  insights,
            }) + "\n")

    def get_agent_context(self) -> str:
        """
        Returns a full context string for the LLM system prompt
        that encodes everything learned about the user.
        """
        lines = [
            "=== AIOS Personal Context (learned over time) ===",
            self.preferences.to_prompt_context(),
            "",
            self.patterns.to_prompt_context(),
        ]

        # Recent outcome stats
        if self._outcomes:
            recent   = self._outcomes[-20:]
            success  = sum(1 for o in recent if o.success)
            lines.append(
                f"\nRecent agent performance: "
                f"{success}/{len(recent)} successful "
                f"({success/len(recent):.0%} success rate)"
            )

        # Load saved insights
        insights_path = LEARNING_DIR / "insights.jsonl"
        if insights_path.exists():
            try:
                last_insights = insights_path.read_text().strip().split("\n")[-1]
                data = json.loads(last_insights)
                lines.append(f"\nLatest learned insights:\n{data['insights'][:500]}")
            except Exception:
                pass

        return "\n".join(lines)

    def status(self) -> dict:
        recent = self._outcomes[-20:] if self._outcomes else []
        success_rate = (
            sum(1 for o in recent if o.success) / len(recent)
            if recent else 0
        )
        return {
            "total_outcomes":     len(self._outcomes),
            "recent_success_rate":f"{success_rate:.0%}",
            "autonomous_trust":   self.preferences.prefs.get("autonomous_trust", 0.5),
            "custom_rules":       len(self.preferences.get_rules()),
            "best_auto_window":   self.patterns.best_autonomous_window(),
        }
