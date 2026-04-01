#!/usr/bin/env python3
"""
AIOS Conversation Context Window Manager
Manages conversation history to stay within LLM context limits.

Features:
  - Token-based budgeting (estimates tokens from text length)
  - Automatic truncation of oldest messages when limit reached
  - Summarization of dropped messages (LLM-powered)
  - Priority preservation (important messages kept longer)
  - Sliding window with smart retention
"""

import json
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

logger = logging.getLogger("aios.context_manager")


@dataclass
class ContextMessage:
    role: str
    content: str
    timestamp: float = field(default_factory=time.time)
    token_estimate: int = 0
    importance: float = 0.5  # 0.0-1.0, higher = keep longer
    summarized: bool = False

    def __post_init__(self):
        if self.token_estimate == 0:
            self.token_estimate = estimate_tokens(self.content)


def estimate_tokens(text: str) -> int:
    """Estimate token count from text length (rough approximation)."""
    if not text:
        return 0
    chars = len(text)
    return max(1, math.ceil(chars / 4))


class ContextWindowManager:
    """
    Manages conversation history within token/message limits.
    Uses a sliding window approach with smart summarization.
    """

    def __init__(self, max_tokens: int = 4096, max_messages: int = 20,
                 system_prompt: str = ""):
        self.max_tokens = max_tokens
        self.max_messages = max_messages
        self.system_prompt = system_prompt
        self.messages: list[ContextMessage] = []
        self.summaries: list[str] = []
        self._total_tokens = 0

    def add(self, role: str, content: str, importance: float = 0.5):
        """Add a message and enforce limits."""
        msg = ContextMessage(role=role, content=content, importance=importance)
        self.messages.append(msg)
        self._total_tokens += msg.token_estimate
        self._enforce_limits()

    def _enforce_limits(self):
        """Trim messages to stay within limits."""
        while len(self.messages) > self.max_messages:
            self._remove_oldest()

        while self._total_tokens > self.max_tokens and len(self.messages) > 2:
            self._remove_oldest()

    def _remove_oldest(self):
        """Remove or summarize the oldest non-important message."""
        candidates = [
            (i, m) for i, m in enumerate(self.messages)
            if not m.summarized and m.importance < 0.8
        ]

        if not candidates:
            candidates = [(i, m) for i, m in enumerate(self.messages)]

        if candidates:
            idx, msg = min(candidates, key=lambda x: x[1].timestamp)
            if not msg.summarized and len(msg.content) > 50:
                self.summaries.append(
                    f"[Earlier: {msg.role} said: {msg.content[:80]}...]"
                )
            self._total_tokens -= msg.token_estimate
            self.messages.pop(idx)

    def summarize_oldest(self) -> str:
        """Summarize and remove oldest messages to free context space."""
        if len(self.messages) <= 2:
            return ""

        to_summarize = self.messages[:len(self.messages) // 2]
        summary_text = "\n".join(
            f"{m.role}: {m.content[:100]}" for m in to_summarize
        )

        self.summaries.append(f"[Conversation summary: {len(to_summarize)} messages]")
        self.messages = self.messages[len(self.messages) // 2:]
        self._total_tokens = sum(m.token_estimate for m in self.messages)

        return summary_text

    def get_history(self) -> list[dict]:
        """Get current conversation history for LLM context."""
        history = []

        if self.system_prompt:
            history.append({"role": "system", "content": self.system_prompt})

        for summary in self.summaries[-3:]:
            history.append({"role": "system", "content": summary})

        for msg in self.messages:
            history.append({"role": msg.role, "content": msg.content})

        return history

    def clear(self):
        """Clear all messages and summaries."""
        self.messages = []
        self.summaries = []
        self._total_tokens = 0

    @property
    def current_tokens(self) -> int:
        return self._total_tokens

    def status(self) -> dict:
        return {
            "message_count": len(self.messages),
            "token_count": self._total_tokens,
            "token_limit": self.max_tokens,
            "message_limit": self.max_messages,
            "summaries": len(self.summaries),
            "usage_percent": round(
                (self._total_tokens / self.max_tokens * 100) if self.max_tokens > 0 else 0, 1
            ),
        }
