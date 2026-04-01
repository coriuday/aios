#!/usr/bin/env python3
"""
AIOS Multi-Model Router
Routes queries to the optimal model based on task type.

Model assignments:
  - Code tasks      → qwen2.5-coder or similar coding model
  - Creative/writing → larger general model
  - Simple questions → small fast model
  - Reasoning/math   → reasoning-optimized model
  - Default          → user's configured default

Fallback: if assigned model unavailable, falls back to default.
"""

import json
import logging
import re
from typing import Optional

logger = logging.getLogger("aios.model_router")

MODEL_PROFILES = {
    "code": {
        "models": ["qwen2.5-coder:7b", "qwen2.5-coder:3b", "deepseek-coder:6.7b"],
        "temperature": 0.2,
        "description": "Code generation, debugging, refactoring",
    },
    "creative": {
        "models": ["qwen3.5:latest", "llama3.1:8b"],
        "temperature": 0.8,
        "description": "Creative writing, brainstorming, storytelling",
    },
    "reasoning": {
        "models": ["qwen3:4b", "qwen3:8b"],
        "temperature": 0.3,
        "description": "Math, logic, analysis, reasoning",
    },
    "simple": {
        "models": ["qwen3:4b", "llama3.2:3b"],
        "temperature": 0.5,
        "description": "Simple questions, facts, quick answers",
    },
    "default": {
        "models": ["qwen3:4b"],
        "temperature": 0.7,
        "description": "General purpose",
    },
}

TASK_INDICATORS = {
    "code": [
        "code", "function", "class", "def ", "import ", "script",
        "debug", "fix this", "error in", "syntax", "compile",
        "python", "javascript", "typescript", "rust", "go ", "java",
        "regex", "algorithm", "api", "endpoint", "database query",
        "sql", "html", "css", "react", "vue", "angular",
        "```", "programming", "refactor", "implement",
    ],
    "creative": [
        "write a story", "poem", "creative", "brainstorm", "imagine",
        "draft an", "compose", "narrative", "fiction", "essay",
        "marketing copy", "tagline", "slogan", "short story",
    ],
    "reasoning": [
        "solve", "calculate", "math", "equation", "prove",
        "analyze", "compare", "evaluate", "why does", "how does",
        "explain the logic", "reason", "deduce",
    ],
    "simple": [
        "what is the", "who is the", "when did the", "where is the", "define ",
        "meaning of ", "how do i ", "quick ", "brief ", "short ",
        "capital of",
    ],
}


class ModelRouter:
    """
    Routes queries to the optimal model based on task classification.
    """

    def __init__(self, default_model: str = "qwen3:4b", available_models: list[str] | None = None):
        self.default_model = default_model
        self.available_models = available_models if available_models else []
        MODEL_PROFILES["default"]["models"] = [default_model]
        self._fallback_checked = False

    def classify_task(self, query: str) -> str:
        """Classify a query into a task type."""
        query_lower = query.lower()
        scores: dict[str, int] = {task: 0 for task in TASK_INDICATORS}

        for task, indicators in TASK_INDICATORS.items():
            for indicator in indicators:
                if indicator in query_lower:
                    scores[task] += 1

        best_task = max(scores, key=lambda t: scores[t])
        if scores[best_task] == 0:
            return "default"
        return best_task

    def route(self, query: str) -> dict:
        task_type = self.classify_task(query)
        profile = MODEL_PROFILES[task_type]

        selected_model = self.default_model
        if self.available_models:
            for candidate in profile["models"]:
                if candidate in self.available_models:
                    selected_model = candidate
                    break

        return {
            "model": selected_model,
            "temperature": profile["temperature"],
            "task_type": task_type,
            "reasoning": f"Task classified as '{task_type}' → using {selected_model}",
        }

    def update_available_models(self, models: list):
        self.available_models = models
