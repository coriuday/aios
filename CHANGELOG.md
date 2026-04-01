# Changelog

All notable changes to AIOS will be documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [0.0.1] — 2026-04-01 — Initial Release

### Added

- **Memory & Knowledge**
  - Vector Memory Engine (`vector_memory.py`) — ChromaDB-powered semantic search across conversations, knowledge, code, actions, and preferences
  - Knowledge Graph Engine (`knowledge_graph.py`) — NetworkX-based entity-relationship reasoning with LLM-powered extraction
  - File Watcher (`file_watcher.py`) — Automatic context indexing of changed files with MD5 hash tracking

- **Tool Integration**
  - MCP Bridge (`mcp_bridge.py`) — Model Context Protocol support connecting to 40+ tools (filesystem, GitHub, web fetch)
  - Browser Engine (`browser_engine.py`) — Playwright-based web automation: navigate, scrape, screenshot, form filling, search
  - Calendar & Email Integration (`calendar_email.py`) — CalDAV, IMAP/SMTP support for personal assistant features
  - Web Search Tool — Enhanced DuckDuckGo search with news support

- **Intelligence**
  - Multi-Agent Orchestrator (`multi_agent.py`) — Planner, researcher, coder, reviewer, summarizer agents for complex tasks
  - Model Router (`model_router.py`) — Intelligent task classification and model selection (code, creative, reasoning, simple)
  - Context Window Manager (`context_manager.py`) — Smart conversation management with token budgeting and summarization

- **Safety & Security**
  - Safety Engine (`safety.py`) — Command AST parsing (not string matching), dangerous path protection, pipe-to-interpreter detection
  - Rate Limiting — Maximum 10 autonomous actions per 5-minute window
  - Action Audit Logging — All autonomous actions logged with undo capability
  - SECURITY.md — Comprehensive security policy and best practices

- **Web Dashboard**
  - FastAPI server (`ui/dashboard/server.py`) — Web UI for monitoring, chat, and system status
  - Modern dark-theme HTML dashboard with real-time status updates

- **Developer Experience**
  - 39 comprehensive tests (`test_enhancements.py`) covering all new features
  - CODE_OF_CONDUCT.md — Contributor Covenant 2.1
  - Updated README.md with full feature documentation and competitive comparison
  - Updated .gitignore with all new file patterns

### Changed

- Daemon now integrates all new engines at startup
- Query handler now uses model routing and context window management
- Status endpoint now reports all feature statuses
- Memory engine now stores to both SQLite and ChromaDB

### Fixed

- Model router fallback to default when assigned model unavailable
- Handler routing for nested actions (sub_action pattern)
- MCP bridge async registration in running event loop

---

## [0.0.1] — 2025-01-01 — Initial Release

### Added
- **Core**
  - AIOS Daemon (`aios-daemon.py`) — Unix socket IPC, async Python
  - Memory Engine — SQLite-backed interaction and context storage
  - Tool Registry — pluggable tool system with 6 built-in tools
  - Agent Orchestrator — file, system, code, research agents
  - Git Agent plugin example

- **AI Shell**
  - `aish` — natural language terminal interface
  - Zsh integration (`aish.zsh`) with Ctrl+A suggest, Ctrl+E explain
  - `ai` and `aios` CLI commands
  - Interactive REPL mode
  - Voice input mode (Whisper)
  - Code generation mode (uses dedicated code model)

- **UI Layer**
  - Hyprland Wayland compositor configuration
  - Waybar status bar with AI status widget and custom CSS
  - Rofi AI launcher with action palette
  - Kitty terminal with AIOS cyber theme
  - Dunst notification config with AIOS styling
  - Neovim config with Ollama AI coding integration (gen.nvim)

- **Installation**
  - `install.sh` — full Arch Linux installer
  - `post-install.sh` — user-level setup helper
  - `uninstall.sh` — clean removal script
  - GPU auto-detection (NVIDIA/AMD/Intel)
  - AUR helper (yay) auto-install

- **AI Models**
  - llama3.2:3b — default general assistant
  - qwen2.5-coder:7b — code generation
  - Whisper base — voice STT
  - Piper TTS — voice output

- **Developer Tools**
  - GitHub Actions CI (lint + tests)
  - pytest test suite
  - Plugin documentation
