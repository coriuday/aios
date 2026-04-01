# Contributing to AIOS

Thank you for your interest in contributing to AIOS!  
We're building an AI-native operating system — every contribution matters.

---

## Ways to Contribute

### 🔧 Tool Plugins
The easiest place to start. Drop a `.py` file in `core/tool-registry/tools/`.

Template:
```python
TOOL_NAME = "my_tool"
TOOL_DESCRIPTION = "What it does"

async def my_tool(param1: str) -> str:
    # your logic
    return result

def register(tool_registry):
    tool_registry.register(TOOL_NAME, my_tool)
```

### 🤖 Agent Plugins
Create a new agent in `core/agent/`. Extend `BaseAgent`:
```python
class MyAgent(BaseAgent):
    name = "my_agent"
    description = "What it does"

    async def run(self, task: AgentTask) -> AgentTask:
        # your logic
        return task
```

### 🎨 UI / Themes
Contribute Hyprland configs, Waybar themes, Rofi themes, or wallpapers.

### 📖 Documentation
Improve docs in the `docs/` folder. Add tutorials, fix typos, translate.

### 🐛 Bug Reports
Open an issue with:
- What you expected
- What happened
- Steps to reproduce
- `aios status` output
- `aios logs 50` output

---

## Development Setup

```bash
git clone https://github.com/yourusername/aios.git
cd aios

# Install in dev mode (no full Arch needed for core logic)
pip install --user httpx aiofiles pydantic rich typer watchdog

# Run daemon directly
python3 core/ai-daemon/aios-daemon.py

# Test AI shell
python3 core/ai-shell/aish.py "hello"
```

## Code Style

- Python: follow PEP 8, use type hints, async where applicable
- Shell: `set -euo pipefail`, quote variables, add comments
- Keep functions small and focused
- Add docstrings to all public functions

## Pull Request Process

1. Fork the repo
2. Create a branch: `git checkout -b feature/my-feature`
3. Make changes with clear commits
4. Test on Arch Linux if possible
5. Open a PR with a clear description

## Code of Conduct

Be kind. Be helpful. Build cool things together.

---

*AIOS is built in the open, by the community, for everyone.*
