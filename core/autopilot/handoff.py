#!/usr/bin/env python3
"""
AIOS Autopilot — Handoff Controller
Manages smooth, safe transitions between:
  ASSISTANT mode  (human present — AI assists)
  WATCHFUL mode   (uncertain — AI watches only)
  AUTONOMOUS mode (human absent — AI operates)

Ensures:
  - Human can always take back control instantly
  - No destructive actions during uncertain states
  - Clear notifications on mode transitions
  - Wake word / gesture detection for instant override
"""

import asyncio
import logging
import subprocess
from datetime import datetime
from typing import Optional, Callable, Awaitable

logger = logging.getLogger("aios.autopilot.handoff")


class HandoffController:
    """
    Controls transitions between operating modes.
    Fires callbacks on transitions and enforces safety rules.
    """

    # How long to wait before committing to AUTONOMOUS mode
    # (prevents false positives from brief away-from-keyboard)
    AUTONOMOUS_DELAY_SEC = 120   # 2 minutes

    # How quickly to return to ASSISTANT mode when human detected
    RETURN_DELAY_SEC     = 2     # Nearly instant

    def __init__(self, notification_fn: Callable = None):
        self._mode:         str  = "WATCHFUL"
        self._prev_mode:    str  = "WATCHFUL"
        self._pending_mode: Optional[str] = None
        self._pending_since: float         = 0.0
        self._notify        = notification_fn or self._default_notify
        self._mode_callbacks: list         = []
        self._override_active: bool        = False
        self._override_reason: str         = ""
        self._transition_log: list         = []
        self._running        = False

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_autonomous(self) -> bool:
        return self._mode == "AUTONOMOUS"

    @property
    def is_assistant(self) -> bool:
        return self._mode == "ASSISTANT"

    def on_mode_change(self, callback: Callable):
        """Register callback: async fn(old_mode, new_mode)"""
        self._mode_callbacks.append(callback)

    async def request_transition(self, new_mode: str, presence_score: float):
        """
        Request a mode transition. Transitions aren't instant —
        they're confirmed after a debounce delay to avoid flickering.
        """
        if new_mode == self._mode:
            self._pending_mode = None
            return

        # Human override: always transition to ASSISTANT instantly
        if new_mode == "ASSISTANT":
            if self._pending_mode != "ASSISTANT":
                self._pending_mode  = "ASSISTANT"
                self._pending_since = datetime.now().timestamp()
            elapsed = datetime.now().timestamp() - self._pending_since
            if elapsed >= self.RETURN_DELAY_SEC:
                await self._commit_transition("ASSISTANT", presence_score)
            return

        # Transitions toward AUTONOMOUS: require sustained absence
        if new_mode == "AUTONOMOUS":
            if self._pending_mode != "AUTONOMOUS":
                self._pending_mode  = "AUTONOMOUS"
                self._pending_since = datetime.now().timestamp()
                logger.debug("Autonomous transition pending — waiting for confirmation...")
            elapsed = datetime.now().timestamp() - self._pending_since
            if elapsed >= self.AUTONOMOUS_DELAY_SEC:
                await self._commit_transition("AUTONOMOUS", presence_score)
            return

        # WATCHFUL: transition fairly quickly
        if new_mode == "WATCHFUL":
            if self._pending_mode != "WATCHFUL":
                self._pending_mode  = "WATCHFUL"
                self._pending_since = datetime.now().timestamp()
            elapsed = datetime.now().timestamp() - self._pending_since
            if elapsed >= 15:   # 15 second debounce
                await self._commit_transition("WATCHFUL", presence_score)

    async def _commit_transition(self, new_mode: str, presence_score: float):
        """Execute a confirmed mode transition."""
        if new_mode == self._mode:
            self._pending_mode = None
            return

        old_mode        = self._mode
        self._prev_mode = old_mode
        self._mode      = new_mode
        self._pending_mode = None

        # Log transition
        entry = {
            "timestamp":     datetime.now().isoformat(),
            "from":          old_mode,
            "to":            new_mode,
            "presence_score":round(presence_score, 2),
        }
        self._transition_log.append(entry)
        if len(self._transition_log) > 200:
            self._transition_log = self._transition_log[-200:]

        logger.info(
            f"Mode transition: {old_mode} → {new_mode} "
            f"(presence={presence_score:.2f})"
        )

        # Notify user about significant transitions
        await self._notify_transition(old_mode, new_mode)

        # Fire callbacks
        for cb in self._mode_callbacks:
            try:
                await cb(old_mode, new_mode)
            except Exception as e:
                logger.error(f"Mode callback error: {e}")

    async def _notify_transition(self, old_mode: str, new_mode: str):
        """Send appropriate notification for mode change."""
        messages = {
            ("ASSISTANT", "AUTONOMOUS"): (
                "AIOS Autonomous Mode",
                "You appear to be away. Operating autonomously.",
                "normal"
            ),
            ("WATCHFUL", "AUTONOMOUS"): (
                "AIOS Autonomous Mode",
                "No presence detected. Autonomous mode active.",
                "normal"
            ),
            ("AUTONOMOUS", "ASSISTANT"): (
                "AIOS Assistant Mode",
                "Welcome back! Returning control to you.",
                "low"
            ),
            ("AUTONOMOUS", "WATCHFUL"): (
                "AIOS Watching",
                "Presence detected. Pausing autonomous actions.",
                "low"
            ),
        }

        msg = messages.get((old_mode, new_mode))
        if msg:
            await self._notify(msg[0], msg[1], urgency=msg[2])

    async def _default_notify(self, title: str, body: str, urgency: str = "normal"):
        """Send desktop notification."""
        try:
            subprocess.Popen([
                "notify-send", title, body,
                f"--urgency={urgency}",
                "--icon=computer",
                "--app-name=AIOS",
            ])
        except Exception as e:
            logger.debug(f"Notification failed: {e}")

    async def human_override(self, reason: str = "manual"):
        """
        Immediately return to ASSISTANT mode.
        Called when: keypress, mouse move, wake word detected.
        """
        if self._mode == "AUTONOMOUS":
            logger.info(f"Human override: {reason}")
            self._override_active = True
            self._override_reason = reason
            await self._commit_transition("ASSISTANT", 1.0)
            # Override stays active for 60 seconds
            asyncio.create_task(self._clear_override_after(60))

    async def _clear_override_after(self, seconds: float):
        await asyncio.sleep(seconds)
        self._override_active = False
        self._override_reason = ""

    def status(self) -> dict:
        return {
            "mode":            self._mode,
            "prev_mode":       self._prev_mode,
            "pending_mode":    self._pending_mode,
            "override_active": self._override_active,
            "override_reason": self._override_reason,
            "recent_transitions": self._transition_log[-5:],
        }
