#!/usr/bin/env python3
"""
AIOS File Watcher — Automatic context indexing
Watches key directories for file changes and updates AIOS context.

Features:
  - Watches ~/Documents, ~/Projects, ~/Downloads for changes
  - Auto-generates summaries of new/modified files
  - Stores file context in vector memory for semantic search
  - Debounces rapid changes to avoid spam
"""

import asyncio
import hashlib
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

logger = logging.getLogger("aios.file_watcher")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
WATCH_CONFIG = AIOS_DIR / "config" / "watch_paths.json"

DEFAULT_WATCH_PATHS = [
    str(Path.home() / "Documents"),
    str(Path.home() / "Projects"),
    str(Path.home() / "Downloads"),
    str(Path.home() / ".config"),
]

IGNORED_EXTENSIONS = {
    ".pyc", ".pyo", ".o", ".so", ".a", ".dll", ".exe",
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".ico",
    ".mp3", ".mp4", ".avi", ".mkv", ".mov",
    ".db", ".sqlite", ".sqlite3",
    ".log", ".tmp", ".swp", ".swo",
}

MAX_FILE_SIZE = 500_000  # 500KB max for indexing


class FileContextIndexer:
    """Generates context summaries for files."""

    def __init__(self, llm_client=None):
        self.llm = llm_client

    async def summarize_file(self, filepath: Path) -> Optional[str]:
        """Generate a brief summary of a file's content."""
        try:
            content = filepath.read_text(errors="replace")
        except Exception:
            return None

        if not content.strip():
            return None

        if len(content) > 5000:
            content = content[:5000] + "\n... (truncated)"

        if self.llm:
            try:
                summary = await self.llm.generate(
                    prompt=f"Summarize this file's purpose and key contents in 2-3 sentences:\n\n{content}",
                    system="You summarize code/text files concisely.",
                )
                return summary[:300]
            except Exception:
                pass

        lines = content.split("\n")
        first_lines = "\n".join(lines[:10])
        return f"File: {filepath.name}\nFirst lines:\n{first_lines}"

    def extract_metadata(self, filepath: Path) -> dict:
        stat = filepath.stat()
        return {
            "path": str(filepath),
            "name": filepath.name,
            "extension": filepath.suffix,
            "size_bytes": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "created": datetime.fromtimestamp(stat.st_ctime).isoformat(),
        }


class FileWatcher:
    """
    Watches directories for file changes and indexes them.
    Uses polling (works everywhere, no inotify dependency needed).
    """

    def __init__(self, watch_paths: list[str] = None, llm_client=None):
        self.watch_paths = watch_paths or DEFAULT_WATCH_PATHS
        self.indexer = FileContextIndexer(llm_client)
        self._file_hashes: dict[str, str] = {}
        self._running = False
        self._callbacks: list[Callable] = []
        self._index_count = 0
        self._last_scan: Optional[float] = None
        self._scan_interval = 60  # seconds between scans

        self._load_existing_hashes()

    def _load_existing_hashes(self):
        for path_str in self.watch_paths:
            path = Path(path_str)
            if path.exists():
                for f in path.rglob("*"):
                    if f.is_file() and f.suffix.lower() not in IGNORED_EXTENSIONS:
                        if f.stat().st_size < MAX_FILE_SIZE:
                            try:
                                self._file_hashes[str(f)] = self._hash_file(f)
                            except Exception:
                                pass

    def _hash_file(self, filepath: Path) -> str:
        h = hashlib.md5()
        try:
            with open(filepath, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    h.update(chunk)
        except Exception:
            return ""
        return h.hexdigest()

    def on_file_change(self, callback: Callable):
        self._callbacks.append(callback)

    async def start(self):
        self._running = True
        logger.info(f"File watcher started on {len(self.watch_paths)} paths")
        asyncio.create_task(self._scan_loop())

    async def _scan_loop(self):
        while self._running:
            try:
                await self._scan()
            except Exception as e:
                logger.error(f"File watcher scan error: {e}")
            await asyncio.sleep(self._scan_interval)

    async def _scan(self):
        self._last_scan = time.time()
        changes = []

        for path_str in self.watch_paths:
            path = Path(path_str)
            if not path.exists():
                continue

            for filepath in path.rglob("*"):
                if not filepath.is_file():
                    continue
                if filepath.suffix.lower() in IGNORED_EXTENSIONS:
                    continue
                if filepath.stat().st_size > MAX_FILE_SIZE:
                    continue

                file_str = str(filepath)
                current_hash = self._hash_file(filepath)
                old_hash = self._file_hashes.get(file_str)

                if old_hash and old_hash != current_hash:
                    changes.append(("modified", filepath))
                elif not old_hash:
                    changes.append(("new", filepath))

                self._file_hashes[file_str] = current_hash

        if changes:
            logger.info(f"File watcher: {len(changes)} changes detected")
            for change_type, filepath in changes[:10]:
                summary = await self.indexer.summarize_file(filepath)
                metadata = self.indexer.extract_metadata(filepath)

                for callback in self._callbacks:
                    try:
                        await callback(change_type, filepath, summary, metadata)
                    except Exception as e:
                        logger.error(f"File change callback error: {e}")

                self._index_count += 1

    async def scan_now(self) -> list[dict]:
        """Force an immediate scan and return changes."""
        changes = []
        for path_str in self.watch_paths:
            path = Path(path_str)
            if not path.exists():
                continue
            for filepath in path.rglob("*"):
                if not filepath.is_file():
                    continue
                if filepath.suffix.lower() in IGNORED_EXTENSIONS:
                    continue
                if filepath.stat().st_size > MAX_FILE_SIZE:
                    continue
                file_str = str(filepath)
                current_hash = self._hash_file(filepath)
                old_hash = self._file_hashes.get(file_str)
                if old_hash and old_hash != current_hash:
                    changes.append({"type": "modified", "path": file_str})
                elif not old_hash:
                    changes.append({"type": "new", "path": file_str})
                self._file_hashes[file_str] = current_hash
        return changes

    def status(self) -> dict:
        return {
            "watch_paths": self.watch_paths,
            "tracked_files": len(self._file_hashes),
            "index_count": self._index_count,
            "last_scan": datetime.fromtimestamp(self._last_scan).isoformat() if self._last_scan else None,
            "scan_interval": self._scan_interval,
        }

    def stop(self):
        self._running = False
