#!/usr/bin/env python3
"""
AIOS Autopilot — Goal Manager
Maintains a prioritized queue of goals/tasks for the autonomous agent.

Goals can be:
  - REACTIVE: triggered by system observations (high CPU, low disk, etc.)
  - SCHEDULED: run at specific times (nightly cleanup, morning briefing)
  - PERSISTENT: ongoing background tasks (indexing, learning)
  - USER: explicitly requested by the human
"""

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time as dt_time
from enum import Enum
from pathlib import Path
from typing import Optional, Callable, Awaitable
import os

logger = logging.getLogger("aios.autopilot.goals")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))


class GoalType(str, Enum):
    REACTIVE   = "reactive"    # Triggered by observations
    SCHEDULED  = "scheduled"   # Time-based
    PERSISTENT = "persistent"  # Always running
    USER       = "user"        # Human-requested


class GoalStatus(str, Enum):
    PENDING   = "pending"
    RUNNING   = "running"
    DONE      = "done"
    FAILED    = "failed"
    CANCELLED = "cancelled"
    DEFERRED  = "deferred"     # Waiting for AUTONOMOUS mode


class GoalPriority(int, Enum):
    CRITICAL = 1    # System stability (disk full, crash)
    HIGH     = 2    # Important but not urgent
    NORMAL   = 3    # Regular tasks
    LOW      = 4    # Background / nice-to-have
    IDLE     = 5    # Only run when completely idle


@dataclass
class Goal:
    """A single goal for the autonomous agent to pursue."""
    id:           str
    title:        str
    description:  str
    goal_type:    GoalType
    priority:     GoalPriority     = GoalPriority.NORMAL
    status:       GoalStatus       = GoalStatus.PENDING
    created_at:   str              = field(default_factory=lambda: datetime.now().isoformat())
    started_at:   Optional[str]    = None
    completed_at: Optional[str]    = None
    result:       Optional[str]    = None
    error:        Optional[str]    = None
    # Execution constraints
    requires_autonomous: bool      = False   # Only run when human absent
    min_mode:     str              = "ASSISTANT"  # ASSISTANT/WATCHFUL/AUTONOMOUS
    allowed_modes: list            = field(default_factory=lambda: ["ASSISTANT","WATCHFUL","AUTONOMOUS"])
    # Retry
    max_retries:  int              = 2
    retry_count:  int              = 0
    # Deduplication
    dedupe_key:   Optional[str]    = None    # Prevent duplicate goals

    def to_dict(self) -> dict:
        return {
            "id":           self.id,
            "title":        self.title,
            "description":  self.description,
            "type":         self.goal_type.value,
            "priority":     self.priority.value,
            "status":       self.status.value,
            "created_at":   self.created_at,
            "started_at":   self.started_at,
            "completed_at": self.completed_at,
            "result":       self.result[:200] if self.result else None,
            "error":        self.error,
        }


class ScheduledGoal:
    """A goal that fires on a schedule."""
    def __init__(self, title: str, description: str,
                 fire_time: dt_time, priority: GoalPriority = GoalPriority.LOW,
                 requires_autonomous: bool = False):
        self.title               = title
        self.description         = description
        self.fire_time           = fire_time
        self.priority            = priority
        self.requires_autonomous = requires_autonomous
        self._last_fired_date    = None

    def should_fire(self) -> bool:
        now = datetime.now()
        if self._last_fired_date == now.date():
            return False
        target = now.replace(
            hour=self.fire_time.hour,
            minute=self.fire_time.minute,
            second=0, microsecond=0
        )
        return now >= target

    def make_goal(self) -> Goal:
        self._last_fired_date = datetime.now().date()
        return Goal(
            id          = str(uuid.uuid4())[:8],
            title       = self.title,
            description = self.description,
            goal_type   = GoalType.SCHEDULED,
            priority    = self.priority,
            requires_autonomous = self.requires_autonomous,
        )


class GoalManager:
    """
    Maintains and prioritizes the autonomous agent's goal queue.
    """

    def __init__(self):
        self._queue:     list[Goal]         = []
        self._history:   list[Goal]         = []
        self._scheduled: list[ScheduledGoal] = []
        self._dedupe:    set[str]           = set()
        self._lock       = asyncio.Lock()
        self._running    = False
        self._setup_default_schedule()

    def _setup_default_schedule(self):
        """Register default scheduled goals."""
        self._scheduled = [

            ScheduledGoal(
                title       = "Morning system briefing",
                description = (
                    "Generate a morning briefing: summarize yesterday's activity, "
                    "check for system updates available, report disk/memory status, "
                    "any anomalies found overnight. Keep it concise — 5 bullet points max."
                ),
                fire_time   = dt_time(8, 0),
                priority    = GoalPriority.LOW,
            ),

            ScheduledGoal(
                title       = "Nightly file indexing",
                description = (
                    "Index recently modified files in the home directory. "
                    "Update the AIOS context database with new file summaries. "
                    "Do not move or modify any files."
                ),
                fire_time   = dt_time(2, 0),
                priority    = GoalPriority.IDLE,
                requires_autonomous = True,
            ),

            ScheduledGoal(
                title       = "Nightly cleanup check",
                description = (
                    "Scan for: temp files older than 7 days in /tmp, "
                    "package cache size, trash bin size, log files over 100MB. "
                    "Report findings but do NOT delete anything — notify human."
                ),
                fire_time   = dt_time(3, 0),
                priority    = GoalPriority.LOW,
                requires_autonomous = True,
            ),

            ScheduledGoal(
                title       = "Weekly system update check",
                description = (
                    "Check if system packages need updating (pacman -Qu). "
                    "Report available updates to the user. "
                    "Do not run the update — only notify."
                ),
                fire_time   = dt_time(9, 0),
                priority    = GoalPriority.LOW,
            ),
        ]

    async def start(self):
        self._running = True
        asyncio.create_task(self._schedule_loop())
        logger.info("Goal manager started")

    async def _schedule_loop(self):
        """Check scheduled goals every minute."""
        while self._running:
            for sg in self._scheduled:
                if sg.should_fire():
                    goal = sg.make_goal()
                    await self.add(goal)
                    logger.info(f"Scheduled goal fired: {goal.title}")
            await asyncio.sleep(60)

    async def add(self, goal: Goal) -> bool:
        """Add a goal to the queue. Returns False if deduplicated."""
        async with self._lock:
            # Deduplication
            if goal.dedupe_key:
                if goal.dedupe_key in self._dedupe:
                    logger.debug(f"Goal deduplicated: {goal.title}")
                    return False
                self._dedupe.add(goal.dedupe_key)

            self._queue.append(goal)
            # Keep sorted by priority
            self._queue.sort(key=lambda g: (g.priority.value, g.created_at))
            logger.info(f"Goal added: [{goal.priority.name}] {goal.title}")
            return True

    def add_reactive(self, title: str, description: str,
                     priority: GoalPriority = GoalPriority.NORMAL,
                     dedupe_key: str = None,
                     requires_autonomous: bool = False) -> Goal:
        """Quick helper to add a reactive goal."""
        goal = Goal(
            id          = str(uuid.uuid4())[:8],
            title       = title,
            description = description,
            goal_type   = GoalType.REACTIVE,
            priority    = priority,
            dedupe_key  = dedupe_key,
            requires_autonomous = requires_autonomous,
        )
        asyncio.create_task(self.add(goal))
        return goal

    async def next(self, mode: str = "ASSISTANT") -> Optional[Goal]:
        """Get the highest priority goal allowed in current mode."""
        async with self._lock:
            for goal in self._queue:
                if goal.status != GoalStatus.PENDING:
                    continue
                if goal.requires_autonomous and mode != "AUTONOMOUS":
                    continue
                if mode not in goal.allowed_modes:
                    continue
                return goal
        return None

    async def mark_running(self, goal: Goal):
        goal.status     = GoalStatus.RUNNING
        goal.started_at = datetime.now().isoformat()

    async def mark_done(self, goal: Goal, result: str = None):
        goal.status       = GoalStatus.DONE
        goal.completed_at = datetime.now().isoformat()
        goal.result       = result
        await self._finish(goal)

    async def mark_failed(self, goal: Goal, error: str = None):
        goal.error = error
        if goal.retry_count < goal.max_retries:
            goal.retry_count += 1
            goal.status       = GoalStatus.PENDING
            logger.warning(f"Goal failed (retry {goal.retry_count}/{goal.max_retries}): {goal.title}")
        else:
            goal.status       = GoalStatus.FAILED
            goal.completed_at = datetime.now().isoformat()
            await self._finish(goal)
            logger.error(f"Goal permanently failed: {goal.title} — {error}")

    async def _finish(self, goal: Goal):
        async with self._lock:
            if goal in self._queue:
                self._queue.remove(goal)
            self._history.append(goal)
            if goal.dedupe_key and goal.dedupe_key in self._dedupe:
                self._dedupe.discard(goal.dedupe_key)
            if len(self._history) > 500:
                self._history = self._history[-500:]

    def queue_summary(self) -> list[dict]:
        return [g.to_dict() for g in self._queue[:20]]

    def history_summary(self, n: int = 20) -> list[dict]:
        return [g.to_dict() for g in self._history[-n:]]

    def stats(self) -> dict:
        done    = sum(1 for g in self._history if g.status == GoalStatus.DONE)
        failed  = sum(1 for g in self._history if g.status == GoalStatus.FAILED)
        pending = len([g for g in self._queue if g.status == GoalStatus.PENDING])
        return {
            "pending":  pending,
            "done":     done,
            "failed":   failed,
            "total":    done + failed,
        }


# ── Reactive Goal Generator ────────────────────────────────────────────────────
class ReactiveGoalGenerator:
    """
    Watches system snapshots and generates reactive goals
    when interesting conditions are detected.
    """

    def __init__(self, goal_manager: GoalManager):
        self.goals = goal_manager
        self._triggered: set[str] = set()

    async def evaluate(self, snapshot) -> list[Goal]:
        """Evaluate snapshot and generate any triggered goals."""
        new_goals = []

        # ── High CPU ─────────────────────────────────────────────────────────
        if snapshot.cpu_percent > 90 and "high_cpu" not in self._triggered:
            self._triggered.add("high_cpu")
            g = self.goals.add_reactive(
                title       = "Investigate high CPU usage",
                description = (
                    f"CPU is at {snapshot.cpu_percent:.0f}%. "
                    f"Top processes: {snapshot.top_processes}. "
                    "Identify the cause. If a process is runaway or stuck, "
                    "suggest what to do. Do NOT kill any process automatically."
                ),
                priority    = GoalPriority.HIGH,
                dedupe_key  = "high_cpu_investigate",
            )
            new_goals.append(g)
        elif snapshot.cpu_percent < 70:
            self._triggered.discard("high_cpu")

        # ── Low Disk ──────────────────────────────────────────────────────────
        if snapshot.disk_free_gb < 3 and "low_disk" not in self._triggered:
            self._triggered.add("low_disk")
            g = self.goals.add_reactive(
                title       = "Low disk space alert",
                description = (
                    f"Disk only has {snapshot.disk_free_gb:.1f}GB free. "
                    "Find the largest directories and files in home. "
                    "Check /tmp, ~/.cache, ~/.local. "
                    "Report findings — do NOT delete anything."
                ),
                priority    = GoalPriority.CRITICAL,
                dedupe_key  = "low_disk_alert",
            )
            new_goals.append(g)
        elif snapshot.disk_free_gb > 10:
            self._triggered.discard("low_disk")

        # ── High Memory ───────────────────────────────────────────────────────
        if snapshot.memory_percent > 90 and "high_mem" not in self._triggered:
            self._triggered.add("high_mem")
            g = self.goals.add_reactive(
                title       = "High memory usage",
                description = (
                    f"Memory at {snapshot.memory_percent:.0f}%. "
                    "Find top memory-consuming processes. "
                    "Report to user — suggest what they can close."
                ),
                priority    = GoalPriority.HIGH,
                dedupe_key  = "high_mem_investigate",
            )
            new_goals.append(g)
        elif snapshot.memory_percent < 75:
            self._triggered.discard("high_mem")

        # ── Zombie processes ──────────────────────────────────────────────────
        if snapshot.zombie_count > 5 and "zombies" not in self._triggered:
            self._triggered.add("zombies")
            g = self.goals.add_reactive(
                title       = "Zombie processes detected",
                description = (
                    f"{snapshot.zombie_count} zombie processes found. "
                    "Identify parent processes. Report to user."
                ),
                priority    = GoalPriority.NORMAL,
                dedupe_key  = "zombie_procs",
            )
            new_goals.append(g)

        # ── Network down ──────────────────────────────────────────────────────
        if not snapshot.network_up and "net_down" not in self._triggered:
            self._triggered.add("net_down")
            g = self.goals.add_reactive(
                title       = "Network connectivity lost",
                description = (
                    "Network appears to be down. "
                    "Check NetworkManager status and available interfaces. "
                    "Notify user with current state."
                ),
                priority    = GoalPriority.HIGH,
                dedupe_key  = "network_down",
            )
            new_goals.append(g)
        elif snapshot.network_up:
            self._triggered.discard("net_down")

        return new_goals
