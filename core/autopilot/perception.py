#!/usr/bin/env python3
"""
AIOS Autopilot — Perception Engine
Continuously observes the system state and returns a rich snapshot
that the cognition engine uses to make decisions.

Observes:
  - Active window and workspace
  - CPU / memory / disk / network
  - File system changes (watchdog)
  - Clipboard content changes
  - Running processes
  - Pending notifications
  - System errors in logs
  - Time and calendar context
"""

import asyncio
import logging
import os
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.autopilot.perception")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))


@dataclass
class SystemSnapshot:
    """Complete snapshot of current system state."""
    timestamp:       str
    # System resources
    cpu_percent:     float        = 0.0
    memory_percent:  float        = 0.0
    memory_used_gb:  float        = 0.0
    disk_percent:    float        = 0.0
    disk_free_gb:    float        = 0.0
    # Activity
    active_window:   str          = ""
    active_workspace:str          = ""
    uptime_hours:    float        = 0.0
    # Processes
    top_processes:   list         = field(default_factory=list)
    zombie_count:    int          = 0
    # Files
    recent_changes:  list         = field(default_factory=list)
    home_dir_size_gb:float        = 0.0
    # Clipboard
    clipboard_text:  str          = ""
    clipboard_changed: bool       = False
    # Network
    network_up:      bool         = True
    bytes_sent_mb:   float        = 0.0
    bytes_recv_mb:   float        = 0.0
    # Alerts
    high_cpu:        bool         = False
    high_memory:     bool         = False
    low_disk:        bool         = False
    # Context
    time_of_day:     str          = ""   # morning/afternoon/evening/night
    is_work_hours:   bool         = True
    pending_alerts:  list         = field(default_factory=list)
    # Raw notes
    notes:           list         = field(default_factory=list)

    def to_prompt_context(self) -> str:
        """Convert snapshot to LLM-readable context string."""
        lines = [
            f"Time: {self.timestamp} ({self.time_of_day})",
            f"CPU: {self.cpu_percent:.1f}%  RAM: {self.memory_percent:.1f}% "
            f"({self.memory_used_gb:.1f}GB used)  "
            f"Disk: {self.disk_percent:.1f}% ({self.disk_free_gb:.1f}GB free)",
        ]
        if self.active_window:
            lines.append(f"Active window: {self.active_window}")
        if self.high_cpu:
            lines.append(f"⚠ HIGH CPU — top: {self.top_processes[:2]}")
        if self.high_memory:
            lines.append(f"⚠ HIGH MEMORY — {self.memory_percent:.1f}%")
        if self.low_disk:
            lines.append(f"⚠ LOW DISK — only {self.disk_free_gb:.1f}GB free")
        if self.recent_changes:
            lines.append(f"Recent file changes: {self.recent_changes[:3]}")
        if self.clipboard_changed and self.clipboard_text:
            preview = self.clipboard_text[:100].replace("\n", " ")
            lines.append(f"Clipboard changed: {preview}...")
        if self.pending_alerts:
            lines.append(f"Pending alerts: {self.pending_alerts}")
        return "\n".join(lines)


class FileWatcher:
    """Watches home directory for file changes."""

    def __init__(self, watch_path: Path = None):
        self.watch_path = watch_path or Path.home()
        self.changes:   list[dict] = []
        self._running   = False

    def start(self):
        try:
            from watchdog.observers import Observer
            from watchdog.events import FileSystemEventHandler

            class Handler(FileSystemEventHandler):
                def __init__(self, watcher):
                    self.watcher = watcher

                def _record(self, event_type, path):
                    # Ignore hidden files, AIOS internal files, temp files
                    p = Path(path)
                    if any(part.startswith(".") for part in p.parts[-3:]):
                        return
                    if str(AIOS_DIR) in path:
                        return
                    if p.suffix in {".tmp", ".swp", ".swo", ".lock"}:
                        return
                    self.watcher.changes.append({
                        "type":      event_type,
                        "path":      path,
                        "timestamp": datetime.now().isoformat(),
                    })
                    if len(self.watcher.changes) > 100:
                        self.watcher.changes = self.watcher.changes[-100:]

                def on_created(self, event):
                    if not event.is_directory:
                        self._record("created", event.src_path)

                def on_modified(self, event):
                    if not event.is_directory:
                        self._record("modified", event.src_path)

                def on_deleted(self, event):
                    self._record("deleted", event.src_path)

            self._observer = Observer()
            self._observer.schedule(Handler(self), str(self.watch_path), recursive=True)
            self._observer.start()
            self._running = True
            logger.info(f"File watcher started on {self.watch_path}")
        except ImportError:
            logger.info("watchdog not installed — file watching disabled")
        except Exception as e:
            logger.warning(f"File watcher failed: {e}")

    def recent(self, n: int = 10) -> list[dict]:
        return self.changes[-n:]

    def stop(self):
        if self._running:
            try:
                self._observer.stop()
                self._observer.join()
            except Exception:
                pass


class PerceptionEngine:
    """
    Continuously samples system state and builds SystemSnapshot objects.
    The autopilot uses these snapshots to make decisions.
    """

    SAMPLE_INTERVAL = 5   # seconds between full snapshots

    def __init__(self):
        self._file_watcher   = FileWatcher()
        self._last_clipboard = ""
        self._snapshots:     list[SystemSnapshot] = []
        self._running        = False

    def start(self):
        self._file_watcher.start()
        self._running = True
        logger.info("Perception engine started")

    async def observe(self) -> SystemSnapshot:
        """Collect a full system snapshot."""
        now    = datetime.now()
        hour   = now.hour

        if 5 <= hour < 12:
            time_of_day = "morning"
        elif 12 <= hour < 17:
            time_of_day = "afternoon"
        elif 17 <= hour < 21:
            time_of_day = "evening"
        else:
            time_of_day = "night"

        snap = SystemSnapshot(
            timestamp   = now.strftime("%Y-%m-%d %H:%M:%S"),
            time_of_day = time_of_day,
            is_work_hours = (9 <= hour < 18) and (now.weekday() < 5),
        )

        # Gather all observations concurrently
        await asyncio.gather(
            self._observe_resources(snap),
            self._observe_processes(snap),
            self._observe_window(snap),
            self._observe_disk(snap),
            self._observe_network(snap),
            self._observe_clipboard(snap),
            return_exceptions=True,
        )

        # File changes
        snap.recent_changes = [
            f"{c['type']}: {Path(c['path']).name}"
            for c in self._file_watcher.recent(5)
        ]

        # Compute alert flags
        snap.high_cpu    = snap.cpu_percent    > 85
        snap.high_memory = snap.memory_percent > 85
        snap.low_disk    = snap.disk_free_gb   < 5

        # Build pending alerts
        if snap.high_cpu:
            snap.pending_alerts.append(f"High CPU: {snap.cpu_percent:.0f}%")
        if snap.high_memory:
            snap.pending_alerts.append(f"High RAM: {snap.memory_percent:.0f}%")
        if snap.low_disk:
            snap.pending_alerts.append(f"Low disk: {snap.disk_free_gb:.1f}GB")

        self._snapshots.append(snap)
        if len(self._snapshots) > 200:
            self._snapshots = self._snapshots[-200:]

        return snap

    async def _observe_resources(self, snap: SystemSnapshot):
        try:
            import psutil
            snap.cpu_percent    = psutil.cpu_percent(interval=0.5)
            mem = psutil.virtual_memory()
            snap.memory_percent = mem.percent
            snap.memory_used_gb = mem.used / (1024**3)
            snap.uptime_hours   = (time.time() - psutil.boot_time()) / 3600
        except ImportError:
            # Fallback: parse /proc
            try:
                with open("/proc/loadavg") as f:
                    load = float(f.read().split()[0])
                cpu_count = os.cpu_count() or 1
                snap.cpu_percent = min(100.0, (load / cpu_count) * 100)

                with open("/proc/meminfo") as f:
                    meminfo = {}
                    for line in f:
                        parts = line.split()
                        if len(parts) >= 2:
                            meminfo[parts[0].rstrip(":")] = int(parts[1])
                total = meminfo.get("MemTotal", 1)
                avail = meminfo.get("MemAvailable", total)
                snap.memory_percent = round((1 - avail / total) * 100, 1)
                snap.memory_used_gb = round((total - avail) * 1024 / (1024**3), 2)
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"Resource observation error: {e}")

    async def _observe_processes(self, snap: SystemSnapshot):
        try:
            import psutil
            procs = []
            for p in psutil.process_iter(["pid", "name", "cpu_percent", "status"]):
                try:
                    info = p.info
                    if info["status"] == "zombie":
                        snap.zombie_count += 1
                    if info["cpu_percent"] and info["cpu_percent"] > 5:
                        procs.append(f"{info['name']}({info['cpu_percent']:.0f}%)")
                except Exception:
                    pass
            snap.top_processes = sorted(procs, key=lambda x: float(x.split("(")[1].rstrip("%)")), reverse=True)[:5]
        except ImportError:
            try:
                result = subprocess.run(
                    ["ps", "aux", "--sort=-%cpu"],
                    capture_output=True, text=True, timeout=5
                )
                lines = result.stdout.strip().split("\n")[1:6]
                snap.top_processes = [
                    f"{l.split()[10]}({l.split()[2]}%)"
                    for l in lines if l.strip()
                ]
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"Process observation error: {e}")

    async def _observe_window(self, snap: SystemSnapshot):
        try:
            # Hyprland active window
            result = subprocess.run(
                ["hyprctl", "activewindow", "-j"],
                capture_output=True, text=True, timeout=2
            )
            if result.returncode == 0:
                import json
                data = json.loads(result.stdout)
                snap.active_window    = data.get("title", "")
                snap.active_workspace = str(data.get("workspace", {}).get("name", ""))
        except Exception:
            pass

    async def _observe_disk(self, snap: SystemSnapshot):
        try:
            import psutil
            usage = psutil.disk_usage("/")
            snap.disk_percent  = usage.percent
            snap.disk_free_gb  = usage.free / (1024**3)
        except ImportError:
            try:
                result = subprocess.run(
                    ["df", "-h", "/"], capture_output=True, text=True, timeout=3
                )
                parts = result.stdout.split("\n")[1].split()
                snap.disk_percent = float(parts[4].rstrip("%"))
                free_str = parts[3]
                mult = {"G": 1, "T": 1024, "M": 0.001}.get(free_str[-1], 1)
                snap.disk_free_gb = float(free_str[:-1]) * mult
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"Disk observation error: {e}")

    async def _observe_network(self, snap: SystemSnapshot):
        try:
            import psutil
            counters  = psutil.net_io_counters()
            snap.bytes_sent_mb = counters.bytes_sent / (1024**2)
            snap.bytes_recv_mb = counters.bytes_recv / (1024**2)
            snap.network_up    = True
        except Exception:
            try:
                result = subprocess.run(
                    ["ping", "-c", "1", "-W", "2", "8.8.8.8"],
                    capture_output=True, timeout=5
                )
                snap.network_up = (result.returncode == 0)
            except Exception:
                snap.network_up = False

    async def _observe_clipboard(self, snap: SystemSnapshot):
        try:
            result = subprocess.run(
                ["wl-paste", "--no-newline"],
                capture_output=True, text=True, timeout=2
            )
            if result.returncode == 0:
                text = result.stdout[:500]
                snap.clipboard_text    = text
                snap.clipboard_changed = (text != self._last_clipboard)
                self._last_clipboard   = text
        except Exception:
            pass

    def latest(self) -> Optional[SystemSnapshot]:
        return self._snapshots[-1] if self._snapshots else None

    def history(self, n: int = 10) -> list[SystemSnapshot]:
        return self._snapshots[-n:]

    def stop(self):
        self._running = False
        self._file_watcher.stop()
