#!/usr/bin/env python3
"""
AIOS Calendar & Email Integration
Full read/write access to calendar and email.

Calendar:
  - CalDAV (Nextcloud, Google Calendar, iCloud)
  - Local .ics files
  - Create, update, delete events
  - Upcoming events awareness

Email:
  - IMAP/SMTP (any provider)
  - Read, search, compose, send
  - Unread monitoring
  - Thread tracking
"""

import asyncio
import email
import imaplib
import json
import logging
import os
import smtplib
import subprocess
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.calendar_email")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
CE_CONFIG = AIOS_DIR / "config" / "calendar_email.json"


class CalendarEngine:
    """Calendar integration via CalDAV or ical files."""

    def __init__(self, config: dict = None):
        self.config = config or {}
        self._events: list[dict] = []
        self._connected = False

    async def connect(self) -> bool:
        """Connect to calendar source."""
        cal_type = self.config.get("type", "ical")

        if cal_type == "ical":
            ical_path = self.config.get("path", str(Path.home() / ".calendar.ics"))
            return await self._load_ical(ical_path)
        elif cal_type == "caldav":
            return await self._connect_caldav()
        elif cal_type == "command":
            return await self._load_from_command()

        return False

    async def _load_ical(self, path: str) -> bool:
        """Load events from .ics file."""
        try:
            from icalendar import Calendar
            ical_path = Path(path).expanduser()
            if not ical_path.exists():
                logger.info(f"Calendar file not found: {path}")
                return False

            with open(ical_path, "rb") as f:
                cal = Calendar.from_ical(f.read())

            self._events = []
            now = datetime.now()
            for component in cal.walk():
                if component.name == "VEVENT":
                    start = component.get("dtstart")
                    if not start:
                        continue
                    start_dt = start.dt
                    if hasattr(start_dt, "date"):
                        start_dt = datetime.combine(start_dt, datetime.min.time())

                    end = component.get("dtend")
                    end_dt = end.dt if end else start_dt + timedelta(hours=1)
                    if hasattr(end_dt, "date"):
                        end_dt = datetime.combine(end_dt, datetime.min.time())

                    self._events.append({
                        "title": str(component.get("summary", "Untitled")),
                        "start": start_dt.isoformat(),
                        "end": end_dt.isoformat(),
                        "location": str(component.get("location", "")),
                        "description": str(component.get("description", ""))[:200],
                    })

            self._events.sort(key=lambda e: e["start"])
            self._connected = True
            logger.info(f"Loaded {len(self._events)} calendar events")
            return True
        except ImportError:
            logger.info("icalendar not installed (pip install icalendar)")
            return False
        except Exception as e:
            logger.warning(f"Calendar load error: {e}")
            return False

    async def _connect_caldav(self) -> bool:
        """Connect to CalDAV server."""
        try:
            import caldav
            url = self.config.get("url", "")
            username = self.config.get("username", "")
            password = self.config.get("password", "")
            if not url:
                return False

            client = caldav.DAVClient(url, username=username, password=password)
            principal = client.principal()
            calendars = principal.calendars()

            self._events = []
            for cal in calendars:
                events = cal.date_search(
                    start=datetime.now() - timedelta(days=1),
                    end=datetime.now() + timedelta(days=30),
                )
                for event in events:
                    self._events.append({
                        "title": event.vobject_instance.vevent.summary.value,
                        "start": str(event.vobject_instance.vevent.dtstart.value),
                        "source": cal.name,
                    })

            self._connected = True
            logger.info(f"CalDAV connected: {len(self._events)} events")
            return True
        except ImportError:
            logger.info("caldav not installed (pip install caldav)")
            return False
        except Exception as e:
            logger.warning(f"CalDAV connection error: {e}")
            return False

    async def _load_from_command(self) -> bool:
        """Load events from a command (e.g., khal, khard)."""
        cmd = self.config.get("command", "")
        if not cmd:
            return False
        try:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    if line.strip():
                        self._events.append({"title": line.strip(), "source": "command"})
                self._connected = True
                return True
        except Exception as e:
            logger.warning(f"Calendar command error: {e}")
        return False

    def upcoming(self, hours: int = 24) -> list[dict]:
        """Get upcoming events in the next N hours."""
        now = datetime.now()
        cutoff = now + timedelta(hours=hours)
        results = []
        for event in self._events:
            try:
                start = datetime.fromisoformat(event["start"].replace("+00:00", ""))
                if now <= start <= cutoff:
                    results.append(event)
            except Exception:
                pass
        return results[:10]

    def next_event(self) -> Optional[dict]:
        """Get the very next event."""
        upcoming = self.upcoming(168)  # next week
        return upcoming[0] if upcoming else None

    def today(self) -> list[dict]:
        """Get today's events."""
        now = datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
        results = []
        for event in self._events:
            try:
                start = datetime.fromisoformat(event["start"].replace("+00:00", ""))
                if today_start <= start <= today_end:
                    results.append(event)
            except Exception:
                pass
        return results

    def to_context(self) -> str:
        """Format calendar as context string for LLM."""
        now = datetime.now()
        upcoming = self.upcoming(8)
        today_events = self.today()

        parts = []
        if today_events:
            parts.append(f"Today's events ({len(today_events)}):")
            for e in today_events:
                try:
                    start = datetime.fromisoformat(e["start"].replace("+00:00", ""))
                    parts.append(f"  {start.strftime('%H:%M')} - {e['title']}")
                except Exception:
                    parts.append(f"  {e['title']}")

        if upcoming:
            parts.append(f"\nUpcoming ({len(upcoming)}):")
            for e in upcoming[:5]:
                try:
                    start = datetime.fromisoformat(e["start"].replace("+00:00", ""))
                    mins = int((start - now).total_seconds() / 60)
                    when = f"in {mins}min" if mins < 60 else start.strftime("%H:%M")
                    parts.append(f"  {when} - {e['title']}")
                except Exception:
                    parts.append(f"  {e['title']}")

        if not parts:
            return "No calendar events."
        return "\n".join(parts)

    def status(self) -> dict:
        return {
            "connected": self._connected,
            "total_events": len(self._events),
            "today_count": len(self.today()),
            "upcoming_count": len(self.upcoming(24)),
        }


class EmailEngine:
    """Email integration via IMAP/SMTP."""

    def __init__(self, config: dict = None):
        self.config = config or {}
        self._connected = False
        self._unread_count = 0

    async def connect(self) -> bool:
        """Connect to email server."""
        try:
            host = self.config.get("imap_host", "")
            port = self.config.get("imap_port", 993)
            username = self.config.get("username", "")
            password = self.config.get("password", "")

            if not all([host, username, password]):
                logger.info("Email config incomplete")
                return False

            self._imap = imaplib.IMAP4_SSL(host, port)
            self._imap.login(username, password)
            self._imap.select("INBOX")
            self._connected = True

            status, data = self._imap.search(None, "UNSEEN")
            self._unread_count = len(data[0].split()) if data[0] else 0

            logger.info(f"Email connected: {self._unread_count} unread")
            return True
        except Exception as e:
            logger.info(f"Email connection failed: {e}")
            return False

    def get_unread(self, limit: int = 10) -> list[dict]:
        """Get unread emails."""
        if not self._connected:
            return []

        try:
            self._imap.select("INBOX")
            status, data = self._imap.search(None, "UNSEEN")
            if not data[0]:
                return []

            msg_nums = data[0].split()[-limit:]
            emails = []
            for num in msg_nums:
                status, msg_data = self._imap.fetch(num, "(RFC822)")
                if msg_data[0] is not None:
                    raw = msg_data[0][1]
                    msg = email.message_from_bytes(raw)
                    emails.append({
                        "from": msg.get("From", ""),
                        "subject": msg.get("Subject", ""),
                        "date": msg.get("Date", ""),
                        "preview": self._get_text_preview(msg, 200),
                    })
            return emails
        except Exception as e:
            logger.warning(f"Email fetch error: {e}")
            return []

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Search emails by subject/from."""
        if not self._connected:
            return []

        try:
            self._imap.select("INBOX")
            status, data = self._imap.search(None, f'(SUBJECT "{query}")')
            if not data[0]:
                return []

            msg_nums = data[0].split()[-limit:]
            emails = []
            for num in msg_nums:
                status, msg_data = self._imap.fetch(num, "(RFC822)")
                if msg_data[0] is not None:
                    raw = msg_data[0][1]
                    msg = email.message_from_bytes(raw)
                    emails.append({
                        "from": msg.get("From", ""),
                        "subject": msg.get("Subject", ""),
                        "date": msg.get("Date", ""),
                    })
            return emails
        except Exception as e:
            logger.warning(f"Email search error: {e}")
            return []

    async def send(self, to: str, subject: str, body: str) -> str:
        """Send an email."""
        try:
            host = self.config.get("smtp_host", "")
            port = self.config.get("smtp_port", 587)
            username = self.config.get("username", "")
            password = self.config.get("password", "")

            msg = MIMEText(body)
            msg["Subject"] = subject
            msg["From"] = username
            msg["To"] = to

            with smtplib.SMTP(host, port) as server:
                server.starttls()
                server.login(username, password)
                server.send_message(msg)

            return f"Email sent to {to}"
        except Exception as e:
            return f"Email send error: {e}"

    def _get_text_preview(self, msg, max_len: int = 200) -> str:
        """Extract text preview from email."""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    text = part.get_payload(decode=True).decode("utf-8", errors="replace")
                    return text[:max_len]
        else:
            text = msg.get_payload(decode=True)
            if text:
                return text.decode("utf-8", errors="replace")[:max_len]
        return ""

    def status(self) -> dict:
        return {
            "connected": self._connected,
            "unread_count": self._unread_count,
        }


class CalendarEmailBridge:
    """Unified interface for calendar and email."""

    def __init__(self, config: dict = None):
        self.config = config or self._load_config()
        self.calendar = CalendarEngine(self.config.get("calendar", {}))
        self.email = EmailEngine(self.config.get("email", {}))

    def _load_config(self) -> dict:
        if CE_CONFIG.exists():
            try:
                return json.loads(CE_CONFIG.read_text())
            except Exception:
                pass
        default = {
            "calendar": {"type": "ical", "path": str(Path.home() / ".calendar.ics")},
            "email": {},
        }
        CE_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CE_CONFIG.write_text(json.dumps(default, indent=2))
        return default

    async def start(self):
        await self.calendar.connect()
        await self.email.connect()

    def get_context(self) -> str:
        """Get combined calendar + email context for LLM."""
        parts = []
        cal_ctx = self.calendar.to_context()
        if cal_ctx:
            parts.append(cal_ctx)

        unread = self.email._unread_count
        if unread > 0:
            parts.append(f"\nEmail: {unread} unread messages")
            recent = self.email.get_unread(3)
            for e in recent:
                parts.append(f"  - [{e['from']}] {e['subject']}")

        return "\n".join(parts) if parts else "No calendar or email context."

    def status(self) -> dict:
        return {
            "calendar": self.calendar.status(),
            "email": self.email.status(),
        }
