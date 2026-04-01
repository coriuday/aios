#!/usr/bin/env python3
"""
AIOS Situational Awareness Engine
Real-time understanding of everything happening in the owner's environment.

Awareness layers:
  1. Screen Vision     — what's on screen right now
  2. Audio Environment — what sounds are happening
  3. Calendar Context  — what's scheduled
  4. Project Context   — what are they working on
  5. Communication     — notifications, messages
  6. Environment       — physical conditions (via sensors)

This is what makes AIOS feel like JARVIS —
it understands the situation without being asked.
"""

import asyncio
import json
import logging
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.situational")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))


class ScreenVision:
    """
    Understands what's currently on screen using LLaVA vision model.
    "What am I looking at?" → AI describes the screen.
    """

    def __init__(self, ollama_host: str = "http://localhost:11434"):
        self.ollama_host   = ollama_host
        self._vision_model = "llava:7b"   # Local vision model
        self._available    = False

    async def check_available(self) -> bool:
        """Check if vision model is available."""
        try:
            import httpx
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.ollama_host}/api/tags")
                if r.status_code == 200:
                    models = [m["name"] for m in r.json().get("models", [])]
                    self._available = any("llava" in m for m in models)
                    if self._available:
                        logger.info(f"Vision model available: {self._vision_model}")
                    else:
                        logger.info("No vision model — run: ollama pull llava:7b")
        except Exception:
            pass
        return self._available

    async def capture_and_describe(self, question: str = None) -> str:
        """Take a screenshot and describe what's on screen."""
        # Take screenshot
        import tempfile, base64
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            tmp = f.name

        try:
            result = subprocess.run(["grim", tmp], capture_output=True, timeout=5)
            if result.returncode != 0:
                return "Screenshot failed"

            # Encode to base64
            with open(tmp, "rb") as f:
                img_b64 = base64.b64encode(f.read()).decode()

            # Send to vision model
            prompt = question or "Describe what's on this screen briefly. Focus on what the user is working on."

            import httpx
            payload = {
                "model":  self._vision_model,
                "prompt": prompt,
                "images": [img_b64],
                "stream": False,
            }
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.post(f"{self.ollama_host}/api/generate", json=payload)
                if r.status_code == 200:
                    return r.json().get("response", "Could not analyze screen")
                return "Vision model error"
        except Exception as e:
            return f"Screen analysis error: {e}"
        finally:
            Path(tmp).unlink(missing_ok=True)

    async def detect_error_on_screen(self) -> Optional[str]:
        """Detect if there's an error message on screen."""
        description = await self.capture_and_describe(
            "Is there any error message, exception, or warning on this screen? "
            "If yes, briefly describe it. If no, say 'none'."
        )
        if "none" in description.lower() or len(description) < 10:
            return None
        return description

    async def get_current_task(self) -> str:
        """Infer what the user is currently working on."""
        return await self.capture_and_describe(
            "What task is this person working on right now? "
            "In one sentence, describe the activity based on what's on screen."
        )


class CalendarContext:
    """
    Reads calendar data to give AIOS time/schedule awareness.
    Supports: CalDAV, iCal files, simple local calendar.
    """

    def __init__(self):
        self._events: list[dict] = []

    async def load_ical(self, ical_path: str) -> bool:
        """Load events from a local .ics file."""
        try:
            from icalendar import Calendar
            with open(ical_path, "rb") as f:
                cal = Calendar.from_ical(f.read())

            self._events = []
            now = datetime.now()
            for component in cal.walk():
                if component.name == "VEVENT":
                    start = component.get("dtstart").dt
                    if hasattr(start, "date"):
                        start_dt = datetime.combine(start, datetime.min.time())
                    else:
                        start_dt = start.replace(tzinfo=None)

                    if start_dt >= now - timedelta(hours=1):
                        self._events.append({
                            "title": str(component.get("summary", "Untitled")),
                            "start": start_dt.isoformat(),
                            "end":   str(component.get("dtend", "")),
                        })
            logger.info(f"Loaded {len(self._events)} calendar events")
            return True
        except ImportError:
            logger.info("icalendar not installed (pip install icalendar)")
        except Exception as e:
            logger.warning(f"Calendar load error: {e}")
        return False

    def upcoming(self, hours: int = 24) -> list[dict]:
        """Get events in the next N hours."""
        now    = datetime.now()
        cutoff = now + timedelta(hours=hours)
        result = []
        for event in self._events:
            try:
                start = datetime.fromisoformat(event["start"])
                if now <= start <= cutoff:
                    result.append(event)
            except Exception:
                pass
        return sorted(result, key=lambda e: e["start"])

    def next_event(self) -> Optional[dict]:
        upcoming = self.upcoming(24)
        return upcoming[0] if upcoming else None

    def to_context(self) -> str:
        events = self.upcoming(8)
        if not events:
            return "No upcoming events in next 8 hours."
        lines = ["Upcoming events:"]
        for e in events[:5]:
            try:
                start = datetime.fromisoformat(e["start"])
                mins  = int((start - datetime.now()).total_seconds() / 60)
                if mins < 60:
                    when = f"in {mins} min"
                else:
                    when = start.strftime("%H:%M")
                lines.append(f"  {when}: {e['title']}")
            except Exception:
                lines.append(f"  {e['title']}")
        return "\n".join(lines)


class ProjectContext:
    """
    Understands what project the user is currently working on.
    Scans git repos, recent files, and active processes.
    """

    async def get_active_project(self) -> Optional[dict]:
        """Detect the current active project from git/files."""
        try:
            # Check current directory git status
            result = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                capture_output=True, text=True,
                cwd=str(Path.home()), timeout=5
            )
            if result.returncode == 0:
                repo_path = result.stdout.strip()
                return await self._analyze_project(repo_path)
        except Exception:
            pass

        # Check active window for clues
        try:
            win_result = subprocess.run(
                ["hyprctl", "activewindow", "-j"],
                capture_output=True, text=True, timeout=2
            )
            if win_result.returncode == 0:
                win_data = json.loads(win_result.stdout)
                title    = win_data.get("title", "")
                return {"name": "Unknown", "active_window": title}
        except Exception:
            pass
        return None

    async def _analyze_project(self, path: str) -> dict:
        """Get project info from a git repo."""
        p = Path(path)
        info = {
            "name":       p.name,
            "path":       path,
            "language":   None,
            "branch":     None,
            "last_commit":None,
            "dirty":      False,
        }

        try:
            # Get branch
            r = subprocess.run(
                ["git", "-C", path, "branch", "--show-current"],
                capture_output=True, text=True, timeout=3
            )
            info["branch"] = r.stdout.strip()

            # Check if dirty
            r2 = subprocess.run(
                ["git", "-C", path, "status", "--short"],
                capture_output=True, text=True, timeout=3
            )
            info["dirty"] = bool(r2.stdout.strip())

            # Last commit
            r3 = subprocess.run(
                ["git", "-C", path, "log", "-1", "--oneline"],
                capture_output=True, text=True, timeout=3
            )
            info["last_commit"] = r3.stdout.strip()

            # Detect language from files
            extensions = [f.suffix for f in p.iterdir() if f.is_file()]
            lang_map   = {
                ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript",
                ".rs": "Rust",   ".go": "Go",         ".rb": "Ruby",
                ".cpp": "C++",   ".java": "Java",
            }
            for ext, lang in lang_map.items():
                if ext in extensions:
                    info["language"] = lang
                    break
        except Exception:
            pass
        return info

    def to_context(self, project: dict) -> str:
        if not project:
            return ""
        parts = [f"Current project: {project.get('name','Unknown')}"]
        if project.get("language"):
            parts.append(f"Language: {project['language']}")
        if project.get("branch"):
            parts.append(f"Branch: {project['branch']}")
        if project.get("dirty"):
            parts.append("Uncommitted changes present")
        if project.get("last_commit"):
            parts.append(f"Last commit: {project['last_commit']}")
        return " | ".join(parts)


class NotificationAwareness:
    """
    Monitors system notifications and gives AIOS awareness of
    what messages/alerts have come in.
    """

    def __init__(self):
        self._pending: list[dict] = []

    async def start_monitoring(self):
        """Hook into dunst's notification pipe."""
        try:
            asyncio.create_task(self._monitor_dunst())
        except Exception as e:
            logger.debug(f"Notification monitoring setup: {e}")

    async def _monitor_dunst(self):
        """Monitor dunst for incoming notifications."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "dunstctl", "history",
                stdout=asyncio.subprocess.PIPE,
            )
            # Re-check periodically
            while True:
                await asyncio.sleep(5)
                proc2 = await asyncio.create_subprocess_exec(
                    "dunstctl", "count", "waiting",
                    stdout=asyncio.subprocess.PIPE,
                )
                out, _ = await proc2.communicate()
                count  = int(out.decode().strip() or "0")
                if count > 0:
                    logger.debug(f"{count} pending notifications")
        except Exception:
            pass

    def add(self, title: str, body: str, app: str = ""):
        self._pending.append({
            "timestamp": datetime.now().isoformat(),
            "title": title,
            "body":  body,
            "app":   app,
        })
        if len(self._pending) > 50:
            self._pending = self._pending[-50:]

    def get_recent(self, n: int = 10) -> list[dict]:
        return self._pending[-n:]

    def to_context(self) -> str:
        recent = self.get_recent(5)
        if not recent:
            return ""
        lines = ["Recent notifications:"]
        for n in recent:
            lines.append(f"  [{n['app']}] {n['title']}: {n['body'][:60]}")
        return "\n".join(lines)


class SituationalAwarenessEngine:
    """
    Combines all awareness layers into a unified situational picture.
    Called by autopilot to enrich AI context with real-time awareness.
    """

    def __init__(self, ollama_host: str = "http://localhost:11434"):
        self.screen        = ScreenVision(ollama_host)
        self.calendar      = CalendarContext()
        self.project       = ProjectContext()
        self.notifications = NotificationAwareness()
        self._running      = False

    async def start(self):
        await self.screen.check_available()
        await self.notifications.start_monitoring()
        self._running = True
        logger.info("Situational Awareness Engine started")

    async def get_full_situation(self, include_screen: bool = False) -> dict:
        """Build a complete situational snapshot."""
        tasks = [
            self.project.get_active_project(),
        ]
        if include_screen and self.screen._available:
            tasks.append(self.screen.get_current_task())

        results = await asyncio.gather(*tasks, return_exceptions=True)
        project_info = results[0] if not isinstance(results[0], Exception) else None
        screen_task  = results[1] if len(results) > 1 and not isinstance(results[1], Exception) else None

        return {
            "timestamp":    datetime.now().isoformat(),
            "project":      project_info,
            "calendar":     self.calendar.upcoming(4),
            "next_event":   self.calendar.next_event(),
            "notifications":self.notifications.get_recent(5),
            "screen_task":  screen_task,
        }

    async def to_prompt_context(self, include_screen: bool = False) -> str:
        """Format all situational awareness as LLM context string."""
        situation = await self.get_full_situation(include_screen)
        parts = []

        # Project
        if situation["project"]:
            parts.append(self.project.to_context(situation["project"]))

        # Calendar
        cal_ctx = self.calendar.to_context()
        if cal_ctx:
            parts.append(cal_ctx)

        # Screen
        if situation.get("screen_task"):
            parts.append(f"Screen activity: {situation['screen_task']}")

        # Notifications
        notif_ctx = self.notifications.to_context()
        if notif_ctx:
            parts.append(notif_ctx)

        return "\n".join(parts) if parts else "No special context."

    async def what_am_i_looking_at(self, question: str = None) -> str:
        """Answer 'what's on my screen?' using vision."""
        if not self.screen._available:
            return ("Vision model not available. "
                    "Install with: ollama pull llava:7b")
        return await self.screen.capture_and_describe(question)
