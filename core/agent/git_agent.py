"""
AIOS Agent Plugin — Git Agent
Helps with Git operations using natural language.

To install: copy this file to ~/.aios/core/agent/
"""

import asyncio
from pathlib import Path

# Import base class (adjust path as needed)
import sys
sys.path.insert(0, str(Path(__file__).parent))

try:
    from orchestrator import BaseAgent, AgentTask
except ImportError:
    # Stub for standalone use
    class BaseAgent:
        name = "base"; description = ""; version = "0.0.1"
        def __init__(self, llm=None, tools=None): self.llm=llm; self.tools=tools; self.task=None
        async def think(self, p, system=None): return f"[mock] {p}"
        async def use_tool(self, t, **kw): return f"[mock tool: {t}]"
        def log_step(self, a, i, o=None): return None
    class AgentTask:
        def __init__(self, **kw): [setattr(self, k,v) for k,v in kw.items()]; self.steps=[]


class GitAgent(BaseAgent):
    """Agent specialized in Git repository operations."""
    name        = "git_agent"
    description = "Git operations: status, log, diff, commit summaries, branch info"
    version     = "0.0.1"

    async def run(self, task: AgentTask) -> AgentTask:
        self.task = task
        task.status = "running"

        desc_lower = task.description.lower()

        # Detect the Git operation needed
        if any(w in desc_lower for w in ["status", "changes", "modified"]):
            result = await self._git_status()
        elif any(w in desc_lower for w in ["log", "history", "commits"]):
            result = await self._git_log()
        elif any(w in desc_lower for w in ["diff", "difference", "what changed"]):
            result = await self._git_diff()
        elif any(w in desc_lower for w in ["branch", "branches"]):
            result = await self._git_branches()
        elif any(w in desc_lower for w in ["summarize", "summary", "explain"]):
            result = await self._git_summary()
        else:
            result = await self._git_general(task.description)

        task.result = result
        task.status = "done"
        return task

    async def _git_status(self) -> str:
        raw = await self.use_tool("run_command", command="git status --short 2>&1")
        self.log_step("git_status", None, raw)
        if "not a git repository" in raw.lower():
            return "Not in a Git repository."
        analysis = await self.think(
            f"Summarize this git status output concisely:\n{raw}",
            system="You are a Git expert. Be brief and helpful.",
        )
        return analysis

    async def _git_log(self) -> str:
        raw = await self.use_tool(
            "run_command",
            command="git log --oneline --graph --decorate -20 2>&1"
        )
        self.log_step("git_log", None, raw)
        analysis = await self.think(
            f"Explain this git history concisely:\n{raw}",
            system="You are a Git expert. Highlight important commits.",
        )
        return analysis

    async def _git_diff(self) -> str:
        raw = await self.use_tool("run_command", command="git diff --stat HEAD 2>&1")
        self.log_step("git_diff", None, raw)
        analysis = await self.think(
            f"Summarize these Git changes:\n{raw}",
            system="You are a Git expert. Be concise.",
        )
        return analysis

    async def _git_branches(self) -> str:
        raw = await self.use_tool("run_command", command="git branch -a 2>&1")
        self.log_step("git_branches", None, raw)
        return f"Branches:\n{raw}"

    async def _git_summary(self) -> str:
        status = await self.use_tool("run_command", command="git status --short 2>&1")
        log    = await self.use_tool("run_command", command="git log --oneline -10 2>&1")
        self.log_step("git_summary", None, {"status": status, "log": log})
        summary = await self.think(
            f"Give a concise summary of this Git repo state:\n"
            f"Status:\n{status}\n\nRecent commits:\n{log}",
            system="You are a Git expert. Give a clear 3-5 sentence summary.",
        )
        return summary

    async def _git_general(self, query: str) -> str:
        context = await self.use_tool("run_command", command="git status --short 2>&1")
        self.log_step("git_general", query, context)
        answer = await self.think(
            f"Git question: {query}\nCurrent status:\n{context}",
            system="You are a Git expert on Linux. Be helpful and concise.",
        )
        return answer


# ── Registration ──────────────────────────────────────────────────────────────
def register(orchestrator):
    """Register this agent with the AIOS orchestrator."""
    agent = GitAgent(orchestrator.llm, orchestrator.tools)
    orchestrator.register(agent)


if __name__ == "__main__":
    async def demo():
        import uuid
        agent = GitAgent()
        task  = AgentTask(
            id=str(uuid.uuid4())[:8],
            description="show git status",
            status="pending",
        )
        result = await agent.run(task)
        print(result.result)

    asyncio.run(demo())
