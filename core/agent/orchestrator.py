#!/usr/bin/env python3
"""
AIOS Agent Orchestrator
Manages and runs AI agents for complex multi-step tasks.
"""

import asyncio
import json
import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))


@dataclass
class AgentTask:
    """Represents a task given to an agent."""
    id:          str
    description: str
    created_at:  str = field(default_factory=lambda: datetime.now().isoformat())
    status:      str = "pending"   # pending | running | done | failed
    result:      Any = None
    steps:       list = field(default_factory=list)
    metadata:    dict = field(default_factory=dict)


@dataclass
class AgentStep:
    """A single step taken by an agent."""
    step_num:    int
    action:      str
    input:       Any
    output:      Any = None
    timestamp:   str = field(default_factory=lambda: datetime.now().isoformat())
    success:     bool = True


class BaseAgent(ABC):
    """Base class for all AIOS agents."""
    name:        str = "base"
    description: str = "Base agent"
    version:     str = "0.0.1"

    def __init__(self, llm_client=None, tool_registry=None):
        self.llm   = llm_client
        self.tools = tool_registry
        self.task: AgentTask | None = None

    @abstractmethod
    async def run(self, task: AgentTask) -> AgentTask:
        pass

    async def think(self, prompt: str, system: str = None) -> str:
        if not self.llm:
            return f"[No LLM client] Prompt: {prompt}"
        return await self.llm.generate(prompt=prompt, system=system)

    async def use_tool(self, tool_name: str, **params) -> Any:
        if not self.tools:
            return f"[No tool registry] Tool: {tool_name}"
        result = await self.tools.execute(tool_name, params)
        return result.get("result", result.get("error", "No result"))

    def log_step(self, action: str, input_data: Any, output: Any = None) -> AgentStep:
        step_num = len(self.task.steps) + 1 if self.task else 0
        step = AgentStep(
            step_num=step_num,
            action=action,
            input=input_data,
            output=output,
        )
        if self.task:
            self.task.steps.append(step.__dict__)
        return step


class FileAgent(BaseAgent):
    """Agent specialized in file system operations."""
    name        = "file_agent"
    description = "Manages files: search, read, organize, summarize"

    async def run(self, task: AgentTask) -> AgentTask:
        self.task = task
        task.status = "running"

        # Step 1: Plan
        plan = await self.think(
            f"I need to help with this file task: {task.description}\n"
            "List 3-5 specific steps I should take. Be concrete.",
            system="You are a file management AI assistant. Be specific and actionable.",
        )
        self.log_step("plan", task.description, plan)

        # Step 2: Execute based on task type
        desc_lower = task.description.lower()

        if "search" in desc_lower or "find" in desc_lower:
            # Extract search term from description
            search_term = await self.think(
                f"Extract only the search term from: '{task.description}'. Reply with just the term."
            )
            result = await self.use_tool("search_files", query=search_term.strip())
            self.log_step("search_files", search_term, result)
            task.result = result

        elif "list" in desc_lower or "show" in desc_lower:
            path = await self.think(
                f"Extract the directory path from: '{task.description}'. Reply with just the path or ~ for home."
            )
            result = await self.use_tool("list_directory", path=path.strip())
            self.log_step("list_directory", path, result)
            task.result = result

        elif "read" in desc_lower or "summarize" in desc_lower or "show content" in desc_lower:
            filepath = await self.think(
                f"Extract the file path from: '{task.description}'. Reply with just the path."
            )
            content  = await self.use_tool("read_file", path=filepath.strip())
            summary  = await self.think(
                f"Summarize this file content concisely:\n\n{content[:3000]}",
                system="You are a helpful file analysis assistant. Be concise."
            )
            self.log_step("read_and_summarize", filepath, summary)
            task.result = summary

        else:
            # General file task — just answer
            answer = await self.think(
                f"Help with this file task: {task.description}",
                system="You are a file management expert on Arch Linux.",
            )
            self.log_step("general_answer", task.description, answer)
            task.result = answer

        task.status = "done"
        return task


class SystemAgent(BaseAgent):
    """Agent for system monitoring and management."""
    name        = "system_agent"
    description = "Monitors and manages system resources, processes, services"

    async def run(self, task: AgentTask) -> AgentTask:
        self.task = task
        task.status = "running"

        # Gather system info
        sys_info = await self.use_tool("get_system_info")
        self.log_step("get_system_info", None, sys_info)

        # Run specific command if needed
        desc_lower = task.description.lower()
        if any(kw in desc_lower for kw in ["process", "cpu", "memory", "ram", "disk"]):
            ps_output = await self.use_tool("run_command", command="ps aux --sort=-%cpu | head -20")
            self.log_step("ps_aux", None, ps_output)

            analysis = await self.think(
                f"User asked: {task.description}\n\nSystem info:\n{sys_info}\n\nProcess list:\n{ps_output}\n\n"
                "Provide a helpful answer:",
                system="You are a Linux system expert. Be concise and helpful.",
            )
            task.result = analysis
        else:
            answer = await self.think(
                f"System task: {task.description}\n\nCurrent system state:\n{sys_info}",
                system="You are a Linux system expert on Arch Linux.",
            )
            task.result = answer

        task.status = "done"
        return task


class CodeAgent(BaseAgent):
    """Agent for code generation and review."""
    name        = "code_agent"
    description = "Generates, reviews, and explains code"

    async def run(self, task: AgentTask) -> AgentTask:
        self.task = task
        task.status = "running"

        # Detect language from task
        lang = await self.think(
            f"What programming language is best for: '{task.description}'? "
            "Reply with only the language name (e.g. Python, Bash, JavaScript)."
        )
        self.log_step("detect_language", task.description, lang)

        system_prompt = (
            f"You are an expert {lang.strip()} developer. "
            "Generate clean, well-commented, production-ready code. "
            "Include error handling. Add a brief usage example at the end."
        )

        code = await self.think(
            f"Write code for: {task.description}",
            system=system_prompt,
        )
        self.log_step("generate_code", task.description, code)
        task.result = code
        task.status = "done"
        return task


class ResearchAgent(BaseAgent):
    """Agent for information gathering and summarization."""
    name        = "research_agent"
    description = "Gathers and synthesizes information on topics"

    async def run(self, task: AgentTask) -> AgentTask:
        self.task = task
        task.status = "running"

        # Check local files first
        search_result = await self.use_tool("search_files", query=task.description.split()[0])
        self.log_step("local_search", task.description, search_result)

        # Synthesize answer
        answer = await self.think(
            f"Research this topic thoroughly: {task.description}\n\n"
            f"Local file context:\n{search_result[:500]}",
            system=(
                "You are a research assistant. Provide a thorough, well-structured response. "
                "Use headings where helpful. Be factual."
            ),
        )
        self.log_step("synthesize", task.description, answer)
        task.result = answer
        task.status = "done"
        return task


# ── Agent Registry ─────────────────────────────────────────────────────────────
class AgentOrchestrator:
    """Manages and dispatches to specialized agents."""

    def __init__(self, llm_client=None, tool_registry=None):
        self.llm   = llm_client
        self.tools = tool_registry
        self._agents: dict[str, BaseAgent] = {}
        self._register_defaults()

    def _register_defaults(self):
        for AgentClass in [FileAgent, SystemAgent, CodeAgent, ResearchAgent]:
            agent = AgentClass(self.llm, self.tools)
            self._agents[agent.name] = agent

    def register(self, agent: BaseAgent):
        self._agents[agent.name] = agent

    def list_agents(self) -> list[dict]:
        return [
            {"name": a.name, "description": a.description, "version": a.version}
            for a in self._agents.values()
        ]

    async def route(self, task_description: str) -> str:
        """Auto-route a task to the best agent."""
        desc_lower = task_description.lower()

        if any(kw in desc_lower for kw in ["file", "folder", "directory", "read", "find file"]):
            agent_name = "file_agent"
        elif any(kw in desc_lower for kw in ["process", "cpu", "memory", "service", "system", "disk"]):
            agent_name = "system_agent"
        elif any(kw in desc_lower for kw in ["code", "script", "function", "class", "program", "write"]):
            agent_name = "code_agent"
        else:
            agent_name = "research_agent"

        return agent_name

    async def run_task(self, description: str, agent_name: str = None) -> AgentTask:
        """Run a task, optionally specifying which agent to use."""
        import uuid
        task = AgentTask(
            id=str(uuid.uuid4())[:8],
            description=description,
        )

        if not agent_name:
            agent_name = await self.route(description)

        agent = self._agents.get(agent_name)
        if not agent:
            task.status = "failed"
            task.result = f"Unknown agent: {agent_name}"
            return task

        return await agent.run(task)


if __name__ == "__main__":
    async def demo():
        from aios_daemon import OllamaClient, ToolRegistry
        llm   = OllamaClient()
        tools = ToolRegistry()
        orch  = AgentOrchestrator(llm, tools)

        print("Available agents:", orch.list_agents())
        task  = await orch.run_task("List files in my home directory")
        print("Result:", task.result)

    asyncio.run(demo())
