#!/usr/bin/env python3
"""
AIOS Daemon — Core background AI service
Manages: LLM communication, context tracking, tool execution, memory
"""

import asyncio
import json
import logging
import os
import signal
import socket
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

# ── Config ────────────────────────────────────────────────────────────────────
AIOS_DIR       = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
SOCKET_PATH    = AIOS_DIR / "daemon.sock"
LOG_PATH       = AIOS_DIR / "logs" / "daemon.log"
MEMORY_DB      = AIOS_DIR / "memory" / "memory.db"
OLLAMA_HOST    = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL  = os.environ.get("AIOS_MODEL", "llama3.2:3b")
CONTEXT_LIMIT  = 20  # messages to keep in rolling context

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("aios-daemon")


# ── Memory Engine ─────────────────────────────────────────────────────────────
class MemoryEngine:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        import sqlite3
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS interactions (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    role        TEXT NOT NULL,
                    content     TEXT NOT NULL,
                    model       TEXT,
                    context     TEXT,
                    tags        TEXT
                );

                CREATE TABLE IF NOT EXISTS context_facts (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    fact_type   TEXT NOT NULL,
                    value       TEXT NOT NULL,
                    ttl_seconds INTEGER DEFAULT 3600
                );

                CREATE TABLE IF NOT EXISTS tool_calls (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp   TEXT NOT NULL,
                    tool_name   TEXT NOT NULL,
                    input       TEXT,
                    output      TEXT,
                    duration_ms INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_interactions_ts
                    ON interactions(timestamp);
                CREATE INDEX IF NOT EXISTS idx_context_facts_type
                    ON context_facts(fact_type);
            """)
        logger.info("Memory database initialized")

    def save_interaction(self, role: str, content: str, model: str = None,
                          context: str = None, tags: list = None):
        import sqlite3
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO interactions (timestamp, role, content, model, context, tags) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now().isoformat(),
                    role,
                    content,
                    model,
                    context,
                    json.dumps(tags or []),
                ),
            )

    def get_recent_interactions(self, limit: int = CONTEXT_LIMIT) -> list[dict]:
        import sqlite3
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT role, content, timestamp FROM interactions "
                "ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"role": r[0], "content": r[1], "timestamp": r[2]} for r in reversed(rows)]

    def save_context_fact(self, fact_type: str, value: str, ttl: int = 3600):
        import sqlite3
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO context_facts (timestamp, fact_type, value, ttl_seconds) "
                "VALUES (?, ?, ?, ?)",
                (datetime.now().isoformat(), fact_type, value, ttl),
            )

    def get_context_facts(self) -> list[dict]:
        import sqlite3
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT fact_type, value, timestamp FROM context_facts "
                "ORDER BY timestamp DESC LIMIT 50"
            ).fetchall()
        return [{"type": r[0], "value": r[1], "timestamp": r[2]} for r in rows]

    def search_interactions(self, query: str, limit: int = 10) -> list[dict]:
        import sqlite3
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT role, content, timestamp FROM interactions "
                "WHERE content LIKE ? ORDER BY timestamp DESC LIMIT ?",
                (f"%{query}%", limit),
            ).fetchall()
        return [{"role": r[0], "content": r[1], "timestamp": r[2]} for r in rows]


# ── Context Engine ────────────────────────────────────────────────────────────
class ContextEngine:
    """Tracks what the user is working on for richer AI context."""

    def __init__(self):
        self.active_window: str = ""
        self.recent_files: list[str] = []
        self.clipboard_hint: str = ""
        self.session_start = datetime.now().isoformat()

    def get_system_context(self) -> str:
        ctx_parts = [
            f"Current time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Session started: {self.session_start}",
            f"OS: Arch Linux (AIOS {os.environ.get('AIOS_VERSION', '0.0.1')})",
        ]
        if self.active_window:
            ctx_parts.append(f"Active window: {self.active_window}")
        if self.recent_files:
            ctx_parts.append(f"Recent files: {', '.join(self.recent_files[:5])}")

        return "\n".join(ctx_parts)

    def update_active_window(self, window: str):
        self.active_window = window

    def add_recent_file(self, filepath: str):
        if filepath not in self.recent_files:
            self.recent_files.insert(0, filepath)
            self.recent_files = self.recent_files[:20]


# ── Tool Registry ─────────────────────────────────────────────────────────────
class ToolRegistry:
    def __init__(self):
        self.tools: dict[str, callable] = {}
        self._register_builtin_tools()

    def _register_builtin_tools(self):
        self.register("run_command",    self._tool_run_command)
        self.register("read_file",      self._tool_read_file)
        self.register("write_file",     self._tool_write_file)
        self.register("list_directory", self._tool_list_directory)
        self.register("search_files",   self._tool_search_files)
        self.register("get_system_info",self._tool_system_info)
        logger.info(f"Registered {len(self.tools)} built-in tools")

    def register(self, name: str, handler: callable):
        self.tools[name] = handler
        logger.debug(f"Tool registered: {name}")

    async def execute(self, tool_name: str, params: dict) -> dict:
        if tool_name not in self.tools:
            return {"error": f"Unknown tool: {tool_name}"}
        start = time.time()
        try:
            result = await self.tools[tool_name](**params)
            duration_ms = int((time.time() - start) * 1000)
            return {"result": result, "duration_ms": duration_ms}
        except Exception as e:
            return {"error": str(e)}

    async def _tool_run_command(self, command: str, cwd: str = None) -> str:
        """Execute a shell command safely."""
        # Blocklist dangerous commands
        blocklist = ["rm -rf /", "mkfs", "dd if=", ":(){:|:&}", "fork bomb"]
        for blocked in blocklist:
            if blocked in command:
                return f"Command blocked for safety: {blocked}"

        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd or str(Path.home()),
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        output = stdout.decode("utf-8", errors="replace")
        if stderr:
            output += f"\nSTDERR: {stderr.decode('utf-8', errors='replace')}"
        return output[:4000]  # Limit output size

    async def _tool_read_file(self, path: str) -> str:
        """Read a file's contents."""
        p = Path(path).expanduser()
        if not p.exists():
            return f"File not found: {path}"
        if p.stat().st_size > 1_000_000:
            return f"File too large to read directly: {p.stat().st_size} bytes"
        return p.read_text(errors="replace")[:8000]

    async def _tool_write_file(self, path: str, content: str) -> str:
        """Write content to a file."""
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return f"Written {len(content)} chars to {path}"

    async def _tool_list_directory(self, path: str = "~") -> str:
        """List directory contents."""
        import subprocess
        p = Path(path).expanduser()
        if not p.exists():
            return f"Directory not found: {path}"
        result = subprocess.run(
            ["ls", "-lah", "--color=never", str(p)],
            capture_output=True, text=True
        )
        return result.stdout[:4000]

    async def _tool_search_files(self, query: str, path: str = "~") -> str:
        """Search for files by name or content."""
        import subprocess
        p = Path(path).expanduser()
        result = subprocess.run(
            ["fd", query, str(p), "--max-results", "20"],
            capture_output=True, text=True, timeout=10
        )
        return result.stdout or f"No files found matching: {query}"

    async def _tool_system_info(self) -> str:
        """Get system information."""
        import subprocess
        parts = []
        for cmd in [["uname", "-a"], ["free", "-h"], ["df", "-h", "/"]]:
            r = subprocess.run(cmd, capture_output=True, text=True)
            parts.append(r.stdout.strip())
        return "\n".join(parts)


# ── LLM Client ────────────────────────────────────────────────────────────────
class OllamaClient:
    def __init__(self, host: str = OLLAMA_HOST):
        self.host = host
        self.session = None

    async def is_available(self) -> bool:
        try:
            import httpx
            async with httpx.AsyncClient() as client:
                r = await client.get(f"{self.host}/api/tags", timeout=5)
                return r.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        try:
            import httpx
            async with httpx.AsyncClient() as client:
                r = await client.get(f"{self.host}/api/tags", timeout=5)
                data = r.json()
                return [m["name"] for m in data.get("models", [])]
        except Exception:
            return []

    async def generate(
        self,
        prompt: str,
        model: str = DEFAULT_MODEL,
        system: str = None,
        history: list = None,
        stream: bool = False,
    ) -> str:
        try:
            import httpx

            messages = []
            if history:
                messages.extend(history)
            messages.append({"role": "user", "content": prompt})

            payload = {
                "model": model,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": 0.7,
                    "num_ctx": 4096,
                },
            }
            if system:
                payload["system"] = system

            async with httpx.AsyncClient(timeout=120) as client:
                r = await client.post(
                    f"{self.host}/api/chat",
                    json=payload,
                )
                r.raise_for_status()
                data = r.json()
                return data["message"]["content"]
        except Exception as e:
            logger.error(f"Ollama generate error: {e}")
            return f"Error communicating with Ollama: {e}"


# ── AIOS Daemon ───────────────────────────────────────────────────────────────
class AIOSDaemon:
    def __init__(self):
        self.memory    = MemoryEngine(MEMORY_DB)
        self.context   = ContextEngine()
        self.tools     = ToolRegistry()
        self.llm       = OllamaClient(OLLAMA_HOST)
        self.running   = False
        self.start_time = datetime.now()

        from model_router import ModelRouter
        from context_manager import ContextWindowManager
        sys.path.insert(0, str(Path(__file__).parent.parent / "memory"))
        from vector_memory import VectorMemoryEngine
        from knowledge_graph import KnowledgeGraphEngine
        sys.path.insert(0, str(Path(__file__).parent.parent / "autopilot"))
        from safety import SafetyEngine
        sys.path.insert(0, str(Path(__file__).parent.parent / "agent"))
        from multi_agent import MultiAgentOrchestrator
        sys.path.insert(0, str(Path(__file__).parent.parent / "tool-registry"))
        from mcp_bridge import MCPBridge
        from browser_engine import BrowserEngine
        from calendar_email import CalendarEmailBridge

        self.model_router = ModelRouter(default_model=DEFAULT_MODEL)
        self.ctx_manager  = ContextWindowManager(max_tokens=4096, max_messages=20)
        self.vector_mem   = VectorMemoryEngine()
        self.knowledge_graph = KnowledgeGraphEngine()
        self.safety       = SafetyEngine()
        self.multi_agent  = MultiAgentOrchestrator(default_model=DEFAULT_MODEL)
        self.mcp_bridge   = MCPBridge()
        self.browser      = BrowserEngine()
        self.cal_email    = CalendarEmailBridge()

        AIOS_DIR.mkdir(parents=True, exist_ok=True)

    async def handle_request(self, data: dict) -> dict:
        """Handle an incoming request from CLI or other clients."""
        action = data.get("action", "query")

        dispatch = {
            "query":       self._handle_query,
            "tool":        self._handle_tool,
            "memory":      self._handle_memory,
            "status":      self._handle_status,
            "models":      self._handle_models,
            "context_set": self._handle_context_set,
            "multi_agent": self._handle_multi_agent,
            "browser":     self._handle_browser,
            "calendar":    self._handle_calendar,
            "knowledge":   self._handle_knowledge,
        }

        handler = dispatch.get(action)
        if not handler:
            return {"error": f"Unknown action: {action}"}

        try:
            return await handler(data)
        except Exception as e:
            logger.error(f"Request handling error: {e}")
            return {"error": str(e)}

    async def _handle_query(self, data: dict) -> dict:
        prompt  = data.get("prompt", "")
        model   = data.get("model", DEFAULT_MODEL)

        route = self.model_router.route(prompt)
        if not data.get("model"):
            model = route["model"]

        self.ctx_manager.add("user", prompt)
        history = self.ctx_manager.get_history()

        system_prompt = f"""You are AIOS — an AI assistant deeply integrated with the user's Arch Linux operating system.
You have access to the user's system context and can help with any task.
You are concise, accurate, and helpful. You can suggest running commands and use tools.

System Context:
{self.context.get_system_context()}
"""
        response = await self.llm.generate(
            prompt=prompt,
            model=model,
            system=system_prompt,
            history=history[-10:],
        )

        self.ctx_manager.add("assistant", response)
        self.memory.save_interaction("user", prompt, model=model)
        self.memory.save_interaction("assistant", response, model=model)

        if self.vector_mem._available:
            self.vector_mem.store("conversations", prompt, {"role": "user", "model": model})
            self.vector_mem.store("conversations", response, {"role": "assistant", "model": model})

        return {"response": response, "model": model, "routing": route}

    async def _handle_tool(self, data: dict) -> dict:
        tool_name = data.get("tool")
        params    = data.get("params", {})
        result    = await self.tools.execute(tool_name, params)
        return result

    async def _handle_memory(self, data: dict) -> dict:
        op = data.get("op", "list")
        if op == "list":
            return {"interactions": self.memory.get_recent_interactions(20)}
        if op == "search":
            query = data.get("query", "")
            return {"results": self.memory.search_interactions(query)}
        if op == "context":
            return {"facts": self.memory.get_context_facts()}
        return {"error": "Unknown memory op"}

    async def _handle_status(self, data: dict) -> dict:
        ollama_up = await self.llm.is_available()
        models    = await self.llm.list_models() if ollama_up else []
        uptime    = str(datetime.now() - self.start_time).split(".")[0]
        self.model_router.update_available_models(models)
        return {
            "status":         "running",
            "uptime":         uptime,
            "ollama":         "online" if ollama_up else "offline",
            "models":         models,
            "default_model":  DEFAULT_MODEL,
            "memory_db":      str(MEMORY_DB),
            "version":        os.environ.get("AIOS_VERSION", "0.0.1"),
            "context_window": self.ctx_manager.status(),
            "vector_memory":  self.vector_mem.status(),
            "knowledge_graph": self.knowledge_graph.stats(),
            "safety":         self.safety.status(),
            "multi_agent":    self.multi_agent.status(),
            "browser":        {"connected": self.browser.is_connected},
            "calendar_email": self.cal_email.status(),
            "mcp":            self.mcp_bridge.status(),
        }

    async def _handle_models(self, data: dict) -> dict:
        models = await self.llm.list_models()
        return {"models": models}

    async def _handle_context_set(self, data: dict) -> dict:
        if "window" in data:
            self.context.update_active_window(data["window"])
        if "file" in data:
            self.context.add_recent_file(data["file"])
        return {"ok": True}

    async def _handle_multi_agent(self, data: dict) -> dict:
        self.multi_agent.llm = self.llm
        task = data.get("task", "")
        use_multi = data.get("multi_agent", True)
        result = await self.multi_agent.solve(task, use_multi_agent=use_multi)
        return result

    async def _handle_browser(self, data: dict) -> dict:
        action = data.get("sub_action", data.get("action", "status"))
        if action == "status":
            return {"connected": self.browser.is_connected}
        elif action == "navigate":
            if not self.browser.is_connected:
                await self.browser.start()
            return await self.browser.navigate(data.get("url", ""))
        elif action == "scrape":
            if not self.browser.is_connected:
                await self.browser.start()
            return await self.browser.scrape_page(data.get("url", ""))
        elif action == "search":
            if not self.browser.is_connected:
                await self.browser.start()
            return {"results": await self.browser.search_and_scrape(data.get("query", ""))}
        elif action == "screenshot":
            if not self.browser.is_connected:
                await self.browser.start()
            return {"path": await self.browser.screenshot()}
        elif action == "content":
            return {"content": await self.browser.get_content()}
        return {"error": f"Unknown browser action: {action}"}

    async def _handle_calendar(self, data: dict) -> dict:
        action = data.get("sub_action", data.get("action", "status"))
        if action == "status":
            return self.cal_email.status()
        elif action == "upcoming":
            hours = data.get("hours", 24)
            return {"events": self.cal_email.calendar.upcoming(hours)}
        elif action == "context":
            return {"context": self.cal_email.get_context()}
        elif action == "send_email":
            return {"result": await self.cal_email.email.send(
                data.get("to", ""), data.get("subject", ""), data.get("body", ""))}
        elif action == "unread":
            return {"emails": self.cal_email.email.get_unread(data.get("limit", 10))}
        return {"error": f"Unknown calendar action: {action}"}

    async def _handle_knowledge(self, data: dict) -> dict:
        action = data.get("sub_action", data.get("action", "status"))
        if action == "status":
            return self.knowledge_graph.stats()
        elif action == "query":
            entity = data.get("entity", "")
            relation = data.get("relation")
            return {"results": self.knowledge_graph.query(entity, relation)}
        elif action == "add_entity":
            self.knowledge_graph.add_entity(
                data.get("name", ""), data.get("type", "concept"), data.get("properties"))
            return {"ok": True}
        elif action == "add_relationship":
            self.knowledge_graph.add_relationship(
                data.get("source", ""), data.get("target", ""),
                data.get("relation", ""), data.get("properties"))
            return {"ok": True}
        elif action == "context":
            return {"context": self.knowledge_graph.get_context_for_query(data.get("query", ""))}
        elif action == "export":
            return self.knowledge_graph.export_graph()
        return {"error": f"Unknown knowledge action: {action}"}

    async def handle_connection(self, reader, writer):
        try:
            raw = await asyncio.wait_for(reader.read(65536), timeout=30)
            request = json.loads(raw.decode("utf-8"))
            response = await self.handle_request(request)
            writer.write(json.dumps(response).encode("utf-8"))
            await writer.drain()
        except Exception as e:
            logger.error(f"Connection error: {e}")
            try:
                error_response = {"error": str(e)}
                writer.write(json.dumps(error_response).encode("utf-8"))
                await writer.drain()
            except Exception:
                pass
        finally:
            writer.close()

    async def start(self):
        # Remove stale socket
        if SOCKET_PATH.exists():
            SOCKET_PATH.unlink()

        SOCKET_PATH.parent.mkdir(parents=True, exist_ok=True)

        server = await asyncio.start_unix_server(
            self.handle_connection,
            path=str(SOCKET_PATH),
        )
        os.chmod(SOCKET_PATH, 0o600)

        self.running = True
        logger.info(f"AIOS Daemon started — socket: {SOCKET_PATH}")
        logger.info(f"Ollama host: {OLLAMA_HOST} | Default model: {DEFAULT_MODEL}")

        # Check Ollama availability
        ollama_ok = await self.llm.is_available()
        if ollama_ok:
            models = await self.llm.list_models()
            self.model_router.update_available_models(models)
            logger.info(f"Ollama online — models: {models}")
        else:
            logger.warning("Ollama not available — start with: systemctl start ollama")

        # Initialize browser (background, no window)
        asyncio.create_task(self.browser.start())

        # Initialize calendar/email
        asyncio.create_task(self.cal_email.start())

        # Connect MCP servers
        mcp_count = await self.mcp_bridge.connect_all()
        if mcp_count > 0:
            self.mcp_bridge.register_with_registry(self.tools)

        logger.info(f"Enhanced features: MCP({mcp_count} servers), Browser, Calendar/Email, Knowledge Graph, Multi-Agent")

        async with server:
            await server.serve_forever()

    def stop(self):
        self.running = False
        if SOCKET_PATH.exists():
            SOCKET_PATH.unlink()
        logger.info("AIOS Daemon stopped")


# ── Entry Point ───────────────────────────────────────────────────────────────
def main():
    daemon = AIOSDaemon()

    def handle_signal(sig, frame):
        logger.info(f"Received signal {sig}, shutting down...")
        daemon.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    logger.info("=" * 50)
    logger.info("AIOS Daemon starting...")
    logger.info(f"AIOS_DIR: {AIOS_DIR}")
    logger.info("=" * 50)

    try:
        asyncio.run(daemon.start())
    except KeyboardInterrupt:
        daemon.stop()


if __name__ == "__main__":
    main()
