#!/usr/bin/env python3
"""
AIOS Multi-Agent Orchestrator
Spawns and coordinates sub-agents for complex tasks.

Instead of one AI doing everything, complex tasks are split:
  - Research agent gathers information
  - Code agent writes solutions
  - Review agent validates results
  - Summary agent compiles final answer

Agent types:
  - researcher: Web search, information gathering
  - coder: Code generation, debugging
  - reviewer: Code review, validation
  - summarizer: Compilation, reporting
  - planner: Task decomposition, coordination
"""

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime
from enum import Enum
from typing import Optional

logger = logging.getLogger("aios.multi_agent")


class AgentRole(Enum):
    PLANNER = "planner"
    RESEARCHER = "researcher"
    CODER = "coder"
    REVIEWER = "reviewer"
    SUMMARIZER = "summarizer"


AGENT_PROMPTS = {
    AgentRole.PLANNER: (
        "You are a task planner. Break down complex tasks into sub-tasks. "
        "For each sub-task, specify which agent type should handle it. "
        "Return a JSON list of sub-tasks with 'description' and 'agent_type' fields."
    ),
    AgentRole.RESEARCHER: (
        "You are a research agent. Gather information, search for facts, "
        "and compile relevant information. Be thorough but concise."
    ),
    AgentRole.CODER: (
        "You are a coding agent. Write clean, efficient code. "
        "Include comments and error handling. Prefer simple solutions."
    ),
    AgentRole.REVIEWER: (
        "You are a code reviewer. Check for bugs, inefficiencies, "
        "security issues, and best practices. Be constructive."
    ),
    AgentRole.SUMMARIZER: (
        "You are a summarizer. Compile results from multiple agents "
        "into a clear, concise final answer. Highlight key findings."
    ),
}


class SubAgent:
    """Represents a single sub-agent execution."""

    def __init__(self, role: AgentRole, task: str, agent_id: str = None):
        self.id = agent_id or str(uuid.uuid4())[:8]
        self.role = role
        self.task = task
        self.result: Optional[str] = None
        self.success = False
        self.duration = 0.0
        self.started_at: Optional[float] = None

    async def execute(self, llm_client, context: str = "", model: str = "qwen3:4b") -> str:
        """Execute the sub-agent task using the LLM."""
        self.started_at = time.time()
        system_prompt = AGENT_PROMPTS[self.role]
        if context:
            system_prompt += f"\n\nContext:\n{context}"

        try:
            result = await llm_client.generate(
                prompt=f"Task: {self.task}",
                system=system_prompt,
                model=model,
            )
            self.result = result
            self.success = True
        except Exception as e:
            self.result = f"Agent error: {e}"
            self.success = False

        self.duration = time.time() - self.started_at
        return self.result


class MultiAgentOrchestrator:
    """
    Coordinates multiple sub-agents to solve complex tasks.
    """

    def __init__(self, llm_client=None, default_model: str = "qwen3:4b"):
        self.llm = llm_client
        self.default_model = default_model
        self._agents: list[SubAgent] = []
        self._runs: list[dict] = []

    async def solve(self, task: str, use_multi_agent: bool = True) -> dict:
        """
        Solve a task, optionally using multiple agents.

        Returns:
            Dict with result, agents_used, and timing info.
        """
        start = time.time()

        if not use_multi_agent or not self.llm:
            agent = SubAgent(AgentRole.SUMMARIZER, task)
            result = await agent.execute(self.llm, model=self.default_model)
            self._agents.append(agent)
            return {
                "result": result,
                "agents_used": 1,
                "duration": time.time() - start,
                "multi_agent": False,
            }

        plan = await self._plan_task(task)
        results = await self._execute_plan(plan)
        final = await self._summarize_results(task, results)

        run_info = {
            "task": task,
            "plan": plan,
            "results": {a.id: {"role": a.role.value, "success": a.success, "duration": a.duration} for a in self._agents},
            "final_result": final[:500],
            "total_duration": time.time() - start,
        }
        self._runs.append(run_info)

        return {
            "result": final,
            "agents_used": len(self._agents),
            "duration": time.time() - start,
            "multi_agent": True,
            "plan": plan,
        }

    async def _plan_task(self, task: str) -> list[dict]:
        """Use the planner agent to break down the task."""
        if not self.llm:
            return [{"description": task, "agent_type": "summarizer"}]

        try:
            result = await self.llm.generate(
                prompt=f"Break down this task into sub-tasks:\n\n{task}\n\n"
                       "Return JSON: [{\"description\": \"...\", \"agent_type\": \"researcher|coder|reviewer|summarizer\"}]",
                system=AGENT_PROMPTS[AgentRole.PLANNER],
                model=self.default_model,
            )

            import re
            clean = re.sub(r"```json|```", "", result).strip()
            plan = json.loads(clean)
            if isinstance(plan, list) and plan:
                return plan
        except Exception as e:
            logger.warning(f"Task planning failed: {e}")

        return [{"description": task, "agent_type": "summarizer"}]

    async def _execute_plan(self, plan: list[dict]) -> list[str]:
        """Execute sub-agents, passing context between them."""
        results = []
        context = ""

        for step in plan:
            role_str = step.get("agent_type", "summarizer")
            try:
                role = AgentRole(role_str)
            except ValueError:
                role = AgentRole.SUMMARIZER

            agent = SubAgent(role, step["description"])
            result = await agent.execute(self.llm, context=context, model=self.default_model)
            self._agents.append(agent)
            results.append(result)

            context += f"\n\n{role.value.upper()} result:\n{result[:500]}"

        return results

    async def _summarize_results(self, original_task: str, results: list[str]) -> str:
        """Use summarizer agent to compile final answer."""
        if not self.llm or len(results) <= 1:
            return results[0] if results else "No results"

        combined = "\n\n---\n\n".join(results)
        summary_agent = SubAgent(AgentRole.SUMMARIZER, f"Compile results for: {original_task}")
        final = await summary_agent.execute(
            self.llm,
            context=f"Original task: {original_task}\n\nAgent results:\n{combined}",
            model=self.default_model,
        )
        self._agents.append(summary_agent)
        return final

    def status(self) -> dict:
        return {
            "total_agents_run": len(self._agents),
            "total_runs": len(self._runs),
            "last_run": self._runs[-1] if self._runs else None,
            "agent_roles": list(set(a.role.value for a in self._agents)),
        }
