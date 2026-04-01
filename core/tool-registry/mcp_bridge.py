#!/usr/bin/env python3
"""
AIOS MCP (Model Context Protocol) Bridge
Connects AIOS to the MCP ecosystem — 1000+ tools instantly available.

MCP lets AIOS connect to:
  - GitHub, GitLab, filesystem tools
  - Database connectors (PostgreSQL, MySQL)
  - Web scraping, API tools
  - Custom MCP servers

Usage:
  1. Install an MCP server (e.g., @modelcontextprotocol/server-filesystem)
  2. Configure in ~/.config/aios/mcp_servers.json
  3. AIOS auto-discovers and registers MCP tools
"""

import asyncio
import json
import logging
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.mcp_bridge")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
MCP_CONFIG = AIOS_DIR / "config" / "mcp_servers.json"


class MCPServer:
    """Represents a single MCP server connection."""

    def __init__(self, name: str, command: str, args: list[str] = None,
                 env: dict = None):
        self.name = name
        self.command = command
        self.args = args or []
        self.env = env or {}
        self._process: Optional[subprocess.Popen] = None
        self._tools: list[dict] = []
        self._connected = False

    async def connect(self) -> bool:
        """Start MCP server and discover tools."""
        try:
            cmd = [self.command] + self.args
            env = {**os.environ, **self.env}
            self._process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                text=True,
            )
            self._connected = True
            await self._discover_tools()
            logger.info(f"MCP server connected: {self.name} ({len(self._tools)} tools)")
            return True
        except Exception as e:
            logger.warning(f"MCP server failed to connect: {self.name} — {e}")
            return False

    async def _discover_tools(self):
        """Discover available tools from MCP server."""
        try:
            request = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/list",
                "params": {},
            }
            self._process.stdin.write(json.dumps(request) + "\n")
            self._process.stdin.flush()

            response_line = self._process.stdout.readline()
            if response_line:
                response = json.loads(response_line)
                self._tools = response.get("result", {}).get("tools", [])
        except Exception as e:
            logger.debug(f"Tool discovery failed for {self.name}: {e}")

    async def call_tool(self, tool_name: str, arguments: dict) -> str:
        """Call an MCP tool."""
        if not self._connected or not self._process:
            return f"MCP server not connected: {self.name}"

        try:
            request = {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            }
            self._process.stdin.write(json.dumps(request) + "\n")
            self._process.stdin.flush()

            response_line = self._process.stdout.readline()
            if response_line:
                response = json.loads(response_line)
                result = response.get("result", {})
                content = result.get("content", [])
                if content:
                    return "\n".join(
                        c.get("text", str(c)) for c in content
                    )
                return json.dumps(result)
            return "No response from MCP tool"
        except Exception as e:
            return f"MCP tool error: {e}"

    def get_tools(self) -> list[dict]:
        return self._tools.copy()

    def disconnect(self):
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except Exception:
                self._process.kill()
        self._connected = False


class MCPBridge:
    """
    Manages all MCP server connections.
    Registers MCP tools with the AIOS tool registry.
    """

    def __init__(self):
        self._servers: dict[str, MCPServer] = {}
        self._tool_map: dict[str, tuple[str, str]] = {}  # tool_name → (server_name, tool_name)
        self._connected = False
        self._load_config()

    def _load_config(self):
        """Load MCP server configuration."""
        if MCP_CONFIG.exists():
            try:
                config = json.loads(MCP_CONFIG.read_text())
                for name, srv_config in config.get("servers", {}).items():
                    self._servers[name] = MCPServer(
                        name=name,
                        command=srv_config.get("command", ""),
                        args=srv_config.get("args", []),
                        env=srv_config.get("env", {}),
                    )
                logger.info(f"Loaded {len(self._servers)} MCP server configs")
            except Exception as e:
                logger.warning(f"Failed to load MCP config: {e}")

        if not self._servers:
            self._create_default_config()

    def _create_default_config(self):
        """Create a default MCP config with common servers."""
        config = {
            "servers": {
                "filesystem": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-filesystem", str(Path.home())],
                    "description": "Filesystem access (read, write, list, search)",
                },
                "github": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-github"],
                    "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": ""},
                    "description": "GitHub integration (repos, issues, PRs)",
                },
                "fetch": {
                    "command": "uvx",
                    "args": ["mcp-server-fetch"],
                    "description": "Web page fetching and extraction",
                },
            }
        }
        MCP_CONFIG.parent.mkdir(parents=True, exist_ok=True)
        MCP_CONFIG.write_text(json.dumps(config, indent=2))
        logger.info(f"Created default MCP config at {MCP_CONFIG}")

    async def connect_all(self) -> int:
        """Connect to all configured MCP servers."""
        connected = 0
        for name, server in self._servers.items():
            if await server.connect():
                connected += 1
                for tool in server.get_tools():
                    tool_name = tool.get("name", "")
                    self._tool_map[f"mcp_{tool_name}"] = (name, tool_name)
        self._connected = connected > 0
        logger.info(f"MCP Bridge: {connected}/{len(self._servers)} servers connected, {len(self._tool_map)} tools available")
        return connected

    async def call_tool(self, tool_name: str, arguments: dict) -> str:
        """Call an MCP tool by name."""
        mapping = self._tool_map.get(tool_name)
        if not mapping:
            return f"MCP tool not found: {tool_name}"
        server_name, actual_tool = mapping
        server = self._servers.get(server_name)
        if not server:
            return f"MCP server not found: {server_name}"
        return await server.call_tool(actual_tool, arguments)

    def get_available_tools(self) -> list[dict]:
        """Get all available MCP tools for registration."""
        tools = []
        for server_name, server in self._servers.items():
            if server._connected:
                for tool in server.get_tools():
                    tools.append({
                        "name": f"mcp_{tool.get('name', '')}",
                        "description": tool.get("description", ""),
                        "server": server_name,
                        "schema": tool.get("inputSchema", {}),
                    })
        return tools

    def register_with_registry(self, tool_registry) -> int:
        """Register all MCP tools with the AIOS tool registry."""
        count = 0
        for tool_info in self.get_available_tools():
            tool_name = tool_info["name"]
            server_name = tool_info["server"]
            schema = tool_info["schema"]

            async def make_handler(srv_name, t_name, tool_schema):
                async def handler(**params):
                    return await self.call_tool(f"mcp_{t_name}", params)
                handler.__doc__ = tool_schema.get("description", "")
                return handler

            import asyncio
            try:
                loop = asyncio.get_running_loop()
                handler = asyncio.ensure_future(make_handler(server_name, tool_name, schema))
            except RuntimeError:
                handler = asyncio.get_event_loop().run_until_complete(
                    make_handler(server_name, tool_name, schema)
                )

            tool_registry.tools[tool_name] = handler
            count += 1

        logger.info(f"Registered {count} MCP tools with tool registry")
        return count

    def status(self) -> dict:
        return {
            "connected": self._connected,
            "servers": {
                name: {
                    "connected": srv._connected,
                    "tools": len(srv.get_tools()),
                }
                for name, srv in self._servers.items()
            },
            "total_tools": len(self._tool_map),
            "config_path": str(MCP_CONFIG),
        }

    def disconnect_all(self):
        for server in self._servers.values():
            server.disconnect()
        self._connected = False
