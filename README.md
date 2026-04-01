# 🤖 AIOS — AI-Native Operating System

> An Arch Linux-based, AI-first operating system where AI is a **first-class citizen** at every layer.  
> Local-first. Privacy-respecting. Open Source. JARVIS-like.

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.10+-3776AB?logo=python)
![Base](https://img.shields.io/badge/base-Arch%20Linux-1793D1?logo=arch-linux)
![WM](https://img.shields.io/badge/WM-Hyprland-blue)
![AI](https://img.shields.io/badge/AI-Ollama%20%7C%20Local%20LLM-green)
![GPU](https://img.shields.io/badge/GPU-CUDA%20%7C%20RTX-76B900)

---

## ✨ What is AIOS?

AIOS is not just a Linux distribution with an AI chatbot slapped on top.  
It is a rethinking of the entire OS interaction model — where AI **understands context, remembers you, and acts autonomously** when appropriate.

### Core Capabilities

| Feature | Description |
|---------|-------------|
| 🧠 **AI Shell** | Talk to your terminal in natural language |
| 👁️ **Presence Engine** | Multi-sensor detection (input, voice, face, Bluetooth, screen lock) |
| 🤖 **Autonomous Mode** | 3 operating modes: ASSISTANT, WATCHFUL, AUTONOMOUS |
| 🔊 **Voice Pipeline** | Wake word → Whisper STT → AI response → Piper TTS |
| 🧠 **Personality Engine** | JARVIS-like personality with rapport tracking and contextual greetings |
| 🏠 **Smart Home** | Home Assistant bridge for lights, climate, scenes |
| 📱 **Device Bridge** | Phone (KDE Connect), SSH, Arduino, MQTT |
| 🖥️ **Full OS Control** | Apps, windows, volume, brightness, network, processes, packages |
| 🔒 **100% Local** | All AI runs on-device via Ollama. No cloud, no telemetry |

### Enhanced Features

| Feature | Description |
|---------|-------------|
| 🧬 **Vector Memory** | ChromaDB-powered semantic search across all interactions |
| 🕸️ **Knowledge Graph** | Entity-relationship reasoning with NetworkX |
| 🔗 **MCP Bridge** | 40+ tools via Model Context Protocol (filesystem, GitHub, web) |
| 🌐 **Browser Automation** | Playwright-based web scraping, form filling, screenshots |
| 📧 **Calendar & Email** | IMAP/SMTP/CalDAV integration for personal assistant features |
| 🤝 **Multi-Agent** | Orchestrator with planner, researcher, coder, reviewer, summarizer |
| 🛡️ **Safety Engine** | Command AST parsing, rate limiting, action audit logging |
| 📊 **Web Dashboard** | FastAPI-based web UI for monitoring and chat |
| 🔄 **File Watcher** | Automatic context indexing of changed files |
| 🧭 **Model Router** | Intelligent routing to optimal model per task type |
| 🪟 **Context Window** | Smart conversation management with token budgeting |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    AIOS Experience Layer                     │
│   AI Shell · Voice · Context HUD · Agents · Web Dashboard   │
├─────────────────────────────────────────────────────────────┤
│                    AIOS Core Services                        │
│  Daemon · Memory (SQLite + ChromaDB + KG) · Tool Registry   │
│  MCP Bridge · Browser · Calendar/Email · Multi-Agent        │
├─────────────────────────────────────────────────────────────┤
│              Autopilot & Intelligence Layer                  │
│  Presence Engine · Perception · Goals · Safety · Learning   │
├─────────────────────────────────────────────────────────────┤
│              UI Layer (Omarchy-inspired)                     │
│       Hyprland · Waybar · Rofi · Kitty · Neovim             │
├─────────────────────────────────────────────────────────────┤
│                    Arch Linux Base                           │
│          Pacman · AUR (yay) · systemd · kernel              │
└─────────────────────────────────────────────────────────────┘
```

---

## 🚀 Quick Start

### Prerequisites

- Arch Linux (fresh install recommended)
- NVIDIA GPU with CUDA support (8GB+ VRAM recommended)
- Ollama installed and running
- Python 3.10+

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/aios.git
cd aios

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browser
python -m playwright install chromium

# Set environment variables
export AIOS_DIR="$HOME/.aios"
export AIOS_MODEL="qwen3:4b"
export OLLAMA_HOST="http://localhost:11434"

# Start the daemon
python core/ai-daemon/aios-daemon.py &

# Start the AI shell
python core/ai-shell/aish.py
```

### Full System Install

```bash
chmod +x install.sh
./install.sh
```

---

## 🧠 AI Models

| Purpose | Model | Size | GPU VRAM |
|---------|-------|------|----------|
| General assistant | `qwen3:4b` | 2.5GB | ~3GB |
| Code assistant | `qwen2.5-coder:7b` | 4.7GB | ~5GB |
| Creative writing | `qwen3.5:latest` | 6.6GB | ~7GB |
| Fast queries | `nemotron-3-nano:4b` | 2.8GB | ~3GB |
| Voice (STT) | Whisper `base` | ~150MB | CPU |
| Voice (TTS) | Piper `en_US-lessac` | ~60MB | CPU |

The **Model Router** automatically selects the best model for each task type.

---

## 🛠️ Commands

### AI Shell (`aish`)

```bash
ai "what files did i edit today"        # Natural language query
ai --voice                               # Voice mode
ai --code "write a python http server"  # Code generation
```

### AIOS Daemon

```bash
aios status                             # Show daemon status
aios models                             # List available models
aios agent list                         # Show available agents
aios memory show                        # Show context memory
aios update                             # Update AIOS + models
```

### Web Dashboard

```bash
python ui/dashboard/server.py           # Start at http://127.0.0.1:8765
```

---

## 📁 Project Structure

```
aios/
├── install.sh                          # Main installer
├── requirements.txt                    # Python dependencies
├── core/
│   ├── ai-daemon/                      # Background AI service
│   │   ├── aios-daemon.py              # Main daemon
│   │   ├── model_router.py             # Multi-model routing
│   │   └── context_manager.py          # Context window management
│   ├── ai-shell/                       # Natural language shell
│   ├── memory/                         # Memory engines
│   │   ├── memory_manager.py           # SQLite memory
│   │   ├── vector_memory.py            # ChromaDB vector memory
│   │   └── knowledge_graph.py          # NetworkX knowledge graph
│   ├── agent/                          # Agent orchestration
│   │   ├── orchestrator.py             # Agent orchestrator
│   │   └── multi_agent.py              # Multi-agent system
│   ├── tool-registry/                  # Pluggable AI tools
│   │   ├── registry.py                 # Tool loader
│   │   ├── mcp_bridge.py              # MCP protocol bridge
│   │   ├── browser_engine.py          # Playwright browser
│   │   ├── calendar_email.py          # Calendar & email
│   │   └── tools/
│   │       └── web_search.py          # Web search tool
│   ├── autopilot/                      # Autonomous loop
│   │   ├── autopilot.py               # Main autopilot
│   │   ├── safety.py                  # Safety engine
│   │   ├── file_watcher.py            # File context indexer
│   │   ├── perception.py              # System perception
│   │   ├── goals.py                   # Goal management
│   │   ├── handoff.py                 # Mode transitions
│   │   └── learning.py                # Learning engine
│   ├── presence/                       # Presence detection
│   ├── voice/                          # Voice pipeline
│   ├── personality/                    # Personality engine
│   ├── situational/                    # Situational awareness
│   ├── smart-home/                     # Home Assistant bridge
│   ├── device-bridge/                  # Device integration
│   └── os-control/                     # OS control
├── ui/
│   ├── dashboard/                      # Web dashboard
│   │   ├── index.html                  # Dashboard UI
│   │   └── server.py                   # FastAPI server
│   ├── hyprland/                       # WM configuration
│   ├── waybar/                         # Status bar
│   ├── rofi/                           # AI launcher
│   ├── kitty/                          # Terminal config
│   └── neovim/                         # Editor config
├── packages/                           # Package lists
├── services/                           # systemd service files
├── scripts/                            # Setup scripts
├── config/                             # Default AIOS config
├── tests/                              # Test suite
│   ├── test_core.py                    # Core tests
│   └── test_enhancements.py            # Enhancement tests (39 tests)
└── docs/                               # Documentation
    ├── ROADMAP.md
    ├── INSTALL.md
    └── CONTRIBUTING.md
```

---

## 🧪 Testing

```bash
# Run all tests
python -m pytest tests/ -v

# Run enhancement tests only
python -m pytest tests/test_enhancements.py -v

# Run with coverage
python -m pytest tests/ --cov=core --cov-report=html
```

---

## 🔒 Security

AIOS includes a multi-layered safety engine:

1. **Command AST Parsing** — Not string matching; actual command structure analysis
2. **Dangerous Command Blocklist** — `rm -rf /`, `dd`, `mkfs`, `curl | bash` blocked
3. **Dangerous Path Protection** — `/dev/sda`, `/etc/shadow`, `/boot` protected
4. **Rate Limiting** — Max 10 autonomous actions per 5 minutes
5. **Action Audit Log** — All actions logged to `~/.aios/logs/safety_audit.log`

See [SECURITY.md](SECURITY.md) for full details.

---

## 🤝 Contributing

AIOS is built in the open. Contributions welcome!  
See [CONTRIBUTING.md](docs/CONTRIBUTING.md) for guidelines.

Key areas needing contributors:
- 🔧 Tool plugins and MCP servers
- 🎨 Themes and UI customization
- 🧪 Hardware compatibility testing
- 📖 Documentation and tutorials
- 🌍 Internationalization
- 🧪 Test coverage improvements

Please read our [Code of Conduct](CODE_OF_CONDUCT.md) before contributing.

---

## 📜 License

MIT — See [LICENSE](LICENSE)

---

## 🙏 Credits

- [Omarchy](https://github.com/basecamp/omarchy) by DHH — UI foundations & inspiration
- [Ollama](https://ollama.ai) — Local LLM runtime
- [Hyprland](https://hyprland.org) — Wayland compositor
- [Arch Linux](https://archlinux.org) — Base OS
- [ChromaDB](https://www.trychroma.com/) — Vector memory
- [NetworkX](https://networkx.org/) — Knowledge graph
- [Playwright](https://playwright.dev/) — Browser automation
- [MCP](https://modelcontextprotocol.io/) — Tool protocol

---

## 📊 Competitive Comparison

| Feature | AIOS | agiresearch/AIOS | ArgentOS | OpenClaw |
|---------|------|------------------|----------|----------|
| Desktop Integration | ✅ Full | ❌ | ❌ | ❌ |
| Presence Detection | ✅ Multi-sensor | ❌ | ✅ Basic | ❌ |
| Autonomous Mode | ✅ 3 modes | ❌ | ✅ | ✅ |
| Voice (STT+TTS) | ✅ Full | ❌ | ✅ | ❌ |
| Personality Engine | ✅ JARVIS-like | ❌ | ❌ | ❌ |
| Smart Home | ✅ Home Assistant | ❌ | ❌ | ❌ |
| Vector Memory | ✅ ChromaDB | ❌ | ✅ | ❌ |
| Knowledge Graph | ✅ NetworkX | ❌ | ❌ | ❌ |
| MCP Support | ✅ 40+ tools | ❌ | ❌ | ✅ |
| Browser Automation | ✅ Playwright | ❌ | ❌ | ❌ |
| Multi-Agent | ✅ Orchestrator | ✅ | ✅ | ❌ |
| Safety Engine | ✅ AST parsing | ❌ | ❌ | ❌ |
| GPU Acceleration | ✅ CUDA | ❌ | ❌ | ❌ |
| Linux Native | ✅ Arch + Hyprland | ❌ | ❌ | ❌ |

---

*Built with love for those who believe the OS should work for you, not the other way around.*
