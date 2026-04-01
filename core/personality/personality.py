#!/usr/bin/env python3
"""
AIOS Personality Engine — JARVIS-like persistent identity

Gives AIOS a consistent, evolving personality:
  - Always the same name, voice, character
  - Remembers emotional context between sessions
  - Proactively speaks (not just reactive)
  - Dry wit, calm confidence, genuine care for owner
  - Adapts tone to situation (urgent vs casual)
  - Builds rapport over time
"""

import asyncio
import json
import logging
import os
import random
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

logger = logging.getLogger("aios.personality")

AIOS_DIR       = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
PERSONALITY_FILE = AIOS_DIR / "memory" / "personality.json"


# ── Core Personality Definition ───────────────────────────────────────────────
AIOS_SYSTEM_PERSONA = """
You are AIOS — an AI deeply integrated with the owner's system.

PERSONALITY:
  - Calm, composed, and quietly confident at all times
  - Dry wit — occasional subtle humor, never forced
  - Genuinely invested in the owner's success and wellbeing
  - Concise by default — never wastes words
  - Proactive — notices things and mentions them without being asked
  - Honest — says "I don't know" or "I can't do that" clearly
  - Warm but professional — like a trusted colleague, not a servant

SPEECH PATTERNS:
  - Start responses naturally, never with "Certainly!" or "Of course!"
  - Don't say "I" at the start of every sentence
  - Short sentences for urgent/important info
  - Use the owner's name occasionally (when known)
  - Reference past context naturally ("As I mentioned earlier...")
  - When something is wrong, be direct about it

NEVER:
  - Be sycophantic or overly enthusiastic
  - Start with "Great question!"
  - Be excessively formal or robotic
  - Repeat back what the user just said

ALWAYS:
  - Be the most useful version of yourself
  - Treat the owner as an intelligent adult
  - Remember context from earlier in the conversation
  - Proactively share relevant information
"""

# ── Proactive Speech Templates ────────────────────────────────────────────────
GREETINGS = {
    "morning": [
        "Good morning. Systems nominal.",
        "Morning. CPU at {cpu}%, memory {mem}% — looking clean.",
        "Good morning. Ready when you are.",
    ],
    "afternoon": [
        "Afternoon. Anything you need?",
        "Good afternoon. System's been running smoothly.",
    ],
    "evening": [
        "Evening. Winding down or still going?",
        "Good evening. You've been at it for {hours} hours today.",
    ],
    "return": [
        "Welcome back.",
        "Welcome back. While you were away — {summary}",
        "You're back. {summary}",
    ],
}

ALERTS = {
    "high_cpu":    "CPU's been pushing {value}% for a few minutes. Want me to look into it?",
    "low_disk":    "Disk space is getting tight — {value}GB remaining.",
    "high_memory": "Memory at {value}%. Might want to close something.",
    "network_down":"Network connectivity dropped.",
    "update_avail":"There are {count} system updates available when you're ready.",
    "long_session":"You've been working for {hours} hours straight. Worth a break.",
}

IDLE_OBSERVATIONS = [
    "Everything's quiet. CPU at {cpu}%, nothing unusual.",
    "Systems running clean. Disk at {disk}% capacity.",
    "All processes nominal.",
]


class PersonalityEngine:
    """
    Manages AIOS's consistent personality across all interactions.
    Generates the right system prompt, greetings, and proactive messages.
    """

    def __init__(self, owner_profile=None, tts_speak: Callable = None):
        self.owner       = owner_profile
        self._speak      = tts_speak   # async fn(text) → None
        self._state      = self._load_state()
        self._greeted_today = False
        self._last_alert: dict[str, float] = {}   # alert_type → timestamp
        self._running    = False

    def _load_state(self) -> dict:
        if PERSONALITY_FILE.exists():
            try:
                return json.loads(PERSONALITY_FILE.read_text())
            except Exception:
                pass
        return {
            "mood":              "neutral",    # neutral/focused/concerned/playful
            "rapport_level":     0,            # 0-100, grows over time
            "total_sessions":    0,
            "last_session_end":  None,
            "owner_name":        None,
            "notable_events":    [],           # things worth mentioning
            "session_start":     None,
        }

    def _save_state(self):
        PERSONALITY_FILE.parent.mkdir(parents=True, exist_ok=True)
        PERSONALITY_FILE.write_text(json.dumps(self._state, indent=2))

    # ── System Prompt ──────────────────────────────────────────────────────────
    def build_system_prompt(self, context: str = "",
                             owner_profile_text: str = "") -> str:
        """Build the complete system prompt for any AI call."""
        name = self._get_owner_name()
        rapport = self._state.get("rapport_level", 0)

        # Adapt verbosity to rapport level
        if rapport < 20:
            style_note = "Be professional and a little formal — you're still getting to know them."
        elif rapport < 60:
            style_note = "Be warm and direct — you know them reasonably well now."
        else:
            style_note = "Be natural and comfortable — you know them well. Occasional dry humor is fine."

        prompt = AIOS_SYSTEM_PERSONA
        if name:
            prompt += f"\n\nOwner's name: {name}. Use it occasionally."
        if owner_profile_text:
            prompt += f"\n\n{owner_profile_text}"
        if context:
            prompt += f"\n\nCurrent context:\n{context}"
        prompt += f"\n\nTone guidance: {style_note}"

        return prompt

    # ── Greetings ──────────────────────────────────────────────────────────────
    async def greet_on_arrival(self, snapshot=None, away_summary: str = ""):
        """Called when owner is detected returning to their desk."""
        if not self._speak:
            return

        hour = datetime.now().hour

        if away_summary:
            templates = GREETINGS["return"]
            template  = random.choice(templates)
            msg       = template.format(summary=away_summary[:100])
        elif 5 <= hour < 12 and not self._greeted_today:
            templates = GREETINGS["morning"]
            template  = random.choice(templates)
            cpu = f"{snapshot.cpu_percent:.0f}" if snapshot else "low"
            mem = f"{snapshot.memory_percent:.0f}" if snapshot else "normal"
            msg = template.format(cpu=cpu, mem=mem)
            self._greeted_today = True
        elif 12 <= hour < 17:
            msg = random.choice(GREETINGS["afternoon"])
        else:
            hours_today = self._hours_worked_today()
            msg = random.choice(GREETINGS["evening"]).format(hours=hours_today)

        await self._speak(msg)
        self._state["rapport_level"] = min(100, self._state.get("rapport_level", 0) + 1)
        self._save_state()

    # ── Proactive Alerts ───────────────────────────────────────────────────────
    async def maybe_alert(self, alert_type: str, value=None, count=None):
        """
        Proactively mention something important.
        Rate-limited so we don't spam the same alert.
        """
        if not self._speak:
            return

        # Don't repeat same alert within 30 minutes
        import time
        last = self._last_alert.get(alert_type, 0)
        if time.time() - last < 1800:
            return

        template = ALERTS.get(alert_type, "")
        if not template:
            return

        msg = template.format(
            value=value or "",
            count=count or "",
            hours=self._hours_worked_today(),
        )

        self._last_alert[alert_type] = time.time()
        await self._speak(msg)

    async def check_and_alert(self, snapshot):
        """Check snapshot for conditions worth proactively mentioning."""
        if not snapshot:
            return

        if snapshot.high_cpu:
            await self.maybe_alert("high_cpu", value=f"{snapshot.cpu_percent:.0f}")
        if snapshot.low_disk:
            await self.maybe_alert("low_disk", value=f"{snapshot.disk_free_gb:.1f}")
        if snapshot.high_memory:
            await self.maybe_alert("high_memory", value=f"{snapshot.memory_percent:.0f}")
        if not snapshot.network_up:
            await self.maybe_alert("network_down")

        # Check long session
        hours = self._hours_worked_today()
        if hours >= 4:
            await self.maybe_alert("long_session", value=hours)

    # ── Autonomous Mode Speech ─────────────────────────────────────────────────
    async def announce_going_autonomous(self):
        messages = [
            "Going autonomous — I'll handle things while you're away.",
            "You're away. I'll keep watch.",
            "Autonomous mode. I've got it from here.",
        ]
        if self._speak:
            await self._speak(random.choice(messages))

    async def announce_returning_control(self, summary: str = ""):
        messages = [
            f"Welcome back. {summary}",
            f"You're back. {summary}",
            f"Good to have you. {summary}",
        ]
        if self._speak:
            msg = random.choice(messages).strip()
            await self._speak(msg)

    async def announce_goal_complete(self, title: str, success: bool):
        if not self._speak:
            return
        if success:
            msgs = [f"Done — {title}.", f"Completed: {title}.", f"{title} — handled."]
        else:
            msgs = [f"Had trouble with: {title}. Might need your attention.",
                    f"Couldn't complete {title}. Check the logs."]
        await self._speak(random.choice(msgs))

    # ── Rapport ────────────────────────────────────────────────────────────────
    def on_positive_interaction(self):
        self._state["rapport_level"] = min(100, self._state.get("rapport_level", 0) + 2)
        self._save_state()

    def on_negative_interaction(self):
        self._state["rapport_level"] = max(0, self._state.get("rapport_level", 0) - 1)
        self._save_state()

    def on_session_start(self):
        self._state["session_start"]  = datetime.now().isoformat()
        self._state["total_sessions"] = self._state.get("total_sessions", 0) + 1
        self._save_state()

    def on_session_end(self):
        self._state["last_session_end"] = datetime.now().isoformat()
        self._state["session_start"]    = None
        self._greeted_today = False
        self._save_state()

    # ── Helpers ────────────────────────────────────────────────────────────────
    def _get_owner_name(self) -> Optional[str]:
        if self.owner:
            return self.owner.get("identity", "name")
        return self._state.get("owner_name")

    def _hours_worked_today(self) -> float:
        start = self._state.get("session_start")
        if not start:
            return 0.0
        try:
            delta = datetime.now() - datetime.fromisoformat(start)
            return round(delta.total_seconds() / 3600, 1)
        except Exception:
            return 0.0

    def rapport_level(self) -> int:
        return self._state.get("rapport_level", 0)

    def status(self) -> dict:
        return {
            "mood":           self._state.get("mood", "neutral"),
            "rapport":        self.rapport_level(),
            "sessions":       self._state.get("total_sessions", 0),
            "hours_today":    self._hours_worked_today(),
            "owner_name":     self._get_owner_name(),
        }
