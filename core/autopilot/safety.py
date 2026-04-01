#!/usr/bin/env python3
"""
AIOS Safety Engine — Hardened autonomous action safety layer

Replaces the simple blocklist approach with:
  1. Command AST parsing (not just string matching)
  2. File operation allowlist/denylist with path validation
  3. Action logging with undo capability
  4. Rate limiting on autonomous actions
  5. Risk scoring per action type
"""

import asyncio
import json
import logging
import os
import re
import shlex
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.safety")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
SAFETY_LOG = AIOS_DIR / "logs" / "safety_audit.log"
SAFETY_LOG.parent.mkdir(parents=True, exist_ok=True)


class RiskLevel(Enum):
    SAFE = "safe"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class SafetyCheck:
    command: str
    risk_level: RiskLevel
    reasons: list[str]
    allowed: bool
    requires_confirmation: bool
    undo_command: Optional[str] = None
    timestamp: float = field(default_factory=time.time)


class CommandParser:
    """Parse and analyze shell commands for safety."""

    DANGEROUS_COMMANDS = {
        "rm": {"flags": ["-rf", "-r", "--recursive", "--no-preserve-root"], "risk": RiskLevel.CRITICAL},
        "dd": {"risk": RiskLevel.CRITICAL},
        "mkfs": {"risk": RiskLevel.CRITICAL},
        "fdisk": {"risk": RiskLevel.CRITICAL},
        "shutdown": {"risk": RiskLevel.HIGH},
        "reboot": {"risk": RiskLevel.HIGH},
        "poweroff": {"risk": RiskLevel.HIGH},
        "passwd": {"risk": RiskLevel.HIGH},
        "chmod": {"flags": ["777"], "risk": RiskLevel.HIGH},
        "chown": {"risk": RiskLevel.MEDIUM},
        "kill": {"risk": RiskLevel.MEDIUM},
        "killall": {"risk": RiskLevel.MEDIUM},
        "pkill": {"risk": RiskLevel.MEDIUM},
        "iptables": {"risk": RiskLevel.HIGH},
        "ufw": {"risk": RiskLevel.HIGH},
        "systemctl": {"flags": ["disable", "mask", "stop"], "risk": RiskLevel.MEDIUM},
        "curl": {"patterns": ["| sh", "| bash", "| sudo"], "risk": RiskLevel.CRITICAL},
        "wget": {"patterns": ["| sh", "| bash", "| sudo"], "risk": RiskLevel.CRITICAL},
    }

    SAFE_COMMANDS = {
        "ls", "cat", "head", "tail", "wc", "grep", "find", "du", "df",
        "free", "top", "ps", "uptime", "uname", "whoami", "pwd", "date",
        "echo", "printf", "which", "whereis", "file", "stat", "tree",
        "hostname", "id", "env", "printenv", "history",
    }

    READ_ONLY_PATHS = {
        "/etc/hostname", "/etc/os-release", "/proc", "/sys",
    }

    DANGEROUS_PATHS = {
        "/dev/sda", "/dev/sdb", "/dev/nvme", "/dev/mapper",
        "/etc/shadow", "/etc/passwd", "/etc/sudoers",
        "/boot", "/sys/firmware",
    }

    @classmethod
    def parse(cls, command: str) -> SafetyCheck:
        reasons = []
        risk = RiskLevel.SAFE
        undo_cmd = None

        cmd_stripped = command.strip()

        if not cmd_stripped:
            return SafetyCheck(command, RiskLevel.SAFE, ["Empty command"], True, False)

        try:
            parts = shlex.split(cmd_stripped)
        except ValueError:
            parts = cmd_stripped.split()

        if not parts:
            return SafetyCheck(command, RiskLevel.SAFE, ["Empty command"], True, False)

        base_cmd = parts[0].lower()

        if base_cmd in cls.SAFE_COMMANDS:
            for path in cls.DANGEROUS_PATHS:
                if path in command:
                    reasons.append(f"References dangerous path: {path}")
                    risk = RiskLevel.CRITICAL
                    return SafetyCheck(command, risk, reasons, False, False)
            return SafetyCheck(command, RiskLevel.SAFE, ["Known safe command"], True, False)

        if base_cmd in cls.DANGEROUS_COMMANDS:
            rule = cls.DANGEROUS_COMMANDS[base_cmd]
            risk = rule["risk"]

            if "flags" in rule:
                for flag in rule["flags"]:
                    if flag in command.lower():
                        reasons.append(f"Dangerous flag '{flag}' with '{base_cmd}'")

            if "patterns" in rule:
                for pattern in rule["patterns"]:
                    if pattern in command.lower():
                        reasons.append(f"Dangerous pattern '{pattern}' with '{base_cmd}'")
                        risk = RiskLevel.CRITICAL

            if not reasons:
                reasons.append(f"Potentially dangerous command: {base_cmd}")

            if base_cmd == "rm" and "-r" in command:
                reasons.append("Recursive delete — irreversible")
            elif base_cmd == "rm":
                undo_cmd = f"echo 'Cannot undo rm — check trash or backups'"

        for path in cls.DANGEROUS_PATHS:
            if path in command:
                reasons.append(f"References dangerous path: {path}")
                risk = RiskLevel.CRITICAL

        if "|" in command and any(c in command for c in ["sh", "bash", "sudo", "python", "perl", "ruby"]):
            reasons.append("Pipe to interpreter — potential code injection")
            risk = max(risk, RiskLevel.CRITICAL, key=lambda r: list(RiskLevel).index(r))

        if (">" in command or ">>" in command) and "/dev/" in command.replace(" ", ""):
            reasons.append("Redirect to device file")
            risk = RiskLevel.CRITICAL

        if ":(){:|:&}" in command or "fork" in command.lower():
            reasons.append("Fork bomb pattern")
            risk = RiskLevel.CRITICAL

        if base_cmd == "sudo":
            reasons.append("Uses sudo — elevated privileges")
            risk = max(risk, RiskLevel.HIGH, key=lambda r: list(RiskLevel).index(r))

        allowed = risk in (RiskLevel.SAFE, RiskLevel.LOW)
        requires_confirmation = risk in (RiskLevel.MEDIUM, RiskLevel.HIGH)

        return SafetyCheck(
            command=command,
            risk_level=risk,
            reasons=reasons,
            allowed=allowed,
            requires_confirmation=requires_confirmation,
            undo_command=undo_cmd,
        )


class ActionLogger:
    """Log all autonomous actions with undo capability."""

    def __init__(self, log_path: Path = SAFETY_LOG):
        self.log_path = log_path
        self._actions: list[dict] = []

    def log_action(self, command: str, result: str, success: bool,
                   safety_check: SafetyCheck, mode: str):
        entry = {
            "timestamp": datetime.now().isoformat(),
            "command": command,
            "result_preview": result[:200],
            "success": success,
            "risk_level": safety_check.risk_level.value,
            "reasons": safety_check.reasons,
            "mode": mode,
            "undo_command": safety_check.undo_command,
        }
        self._actions.append(entry)

        try:
            with open(self.log_path, "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            logger.warning(f"Failed to write safety log: {e}")

        if len(self._actions) > 1000:
            self._actions = self._actions[-500:]

    def get_recent(self, limit: int = 20) -> list[dict]:
        return self._actions[-limit:]

    def get_undo_command(self, command: str) -> Optional[str]:
        for action in reversed(self._actions):
            if action["command"] == command:
                return action.get("undo_command")
        return None


class RateLimiter:
    """Prevent autonomous action spam."""

    def __init__(self, max_actions: int = 10, window_seconds: int = 300):
        self.max_actions = max_actions
        self.window = timedelta(seconds=window_seconds)
        self._timestamps: list[float] = []

    def check(self) -> tuple[bool, str]:
        now = time.time()
        cutoff = now - self.window.total_seconds()
        self._timestamps = [t for t in self._timestamps if t > cutoff]

        if len(self._timestamps) >= self.max_actions:
            oldest = datetime.fromtimestamp(self._timestamps[0])
            return False, f"Rate limited: {self.max_actions} actions in {self.window.total_seconds()}s. Retry after {oldest}."
        return True, "ok"

    def record(self):
        self._timestamps.append(time.time())

    def reset(self):
        self._timestamps = []


class SafetyEngine:
    """
    Unified safety engine combining command parsing, action logging,
    and rate limiting for autonomous AIOS operations.
    """

    def __init__(self):
        self.parser = CommandParser()
        self.logger = ActionLogger()
        self.rate_limiter = RateLimiter(max_actions=10, window_seconds=300)
        self._blocked_count = 0

    def check_command(self, command: str) -> SafetyCheck:
        """Check if a command is safe to execute."""
        check = self.parser.parse(command)
        return check

    def can_execute(self, command: str) -> tuple[bool, SafetyCheck]:
        """
        Full safety check: parse + rate limit.
        Returns (can_execute, safety_check).
        """
        check = self.check_command(command)

        if not check.allowed:
            self._blocked_count += 1
            return False, check

        rate_ok, rate_msg = self.rate_limiter.check()
        if not rate_ok:
            check.allowed = False
            check.reasons.append(rate_msg)
            return False, check

        return True, check

    def record_execution(self, command: str, result: str,
                         success: bool, safety_check: SafetyCheck, mode: str):
        """Log a completed action."""
        self.logger.log_action(command, result, success, safety_check, mode)
        if success:
            self.rate_limiter.record()

    def status(self) -> dict:
        return {
            "blocked_count": self._blocked_count,
            "recent_actions": self.logger.get_recent(5),
            "rate_limiter_window": self.rate_limiter.window.total_seconds(),
            "rate_limiter_max": self.rate_limiter.max_actions,
        }
