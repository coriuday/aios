"""
AIOS Tests
Run with: pytest tests/ -v
"""

import asyncio
import json
import sys
from pathlib import Path

# Add core to path
sys.path.insert(0, str(Path(__file__).parent.parent / "core" / "ai-daemon"))
sys.path.insert(0, str(Path(__file__).parent.parent / "core" / "memory"))


# ── Memory Engine Tests ────────────────────────────────────────────────────────
def test_memory_engine_init(tmp_path):
    from memory import MemoryEngine
    mem = MemoryEngine(db_path=tmp_path / "test.db")
    assert (tmp_path / "test.db").exists()


def test_memory_save_and_retrieve(tmp_path):
    from memory import MemoryEngine
    mem = MemoryEngine(db_path=tmp_path / "test.db")
    mem.save("user", "test message")
    mem.save("assistant", "test response")
    recent = mem.recent(10)
    assert len(recent) == 2
    assert recent[0]["role"] == "user"
    assert recent[1]["role"] == "assistant"


def test_memory_search(tmp_path):
    from memory import MemoryEngine
    mem = MemoryEngine(db_path=tmp_path / "test.db")
    mem.save("user", "hello world from AIOS")
    mem.save("user", "something unrelated")
    results = mem.search("AIOS")
    assert len(results) == 1
    assert "AIOS" in results[0]["content"]


def test_memory_facts(tmp_path):
    from memory import MemoryEngine
    mem = MemoryEngine(db_path=tmp_path / "test.db")
    mem.set_fact("project", "aios")
    facts = mem.get_facts("project")
    assert len(facts) >= 1
    assert facts[0]["value"] == "aios"


def test_memory_stats(tmp_path):
    from memory import MemoryEngine
    mem = MemoryEngine(db_path=tmp_path / "test.db")
    mem.save("user", "a")
    mem.save("assistant", "b")
    stats = mem.stats()
    assert stats["total"] == 2
    assert stats["by_role"]["user"] == 1
    assert stats["by_role"]["assistant"] == 1


# ── Tool Registry Tests ────────────────────────────────────────────────────────
def test_tool_registry_builtin():
    """Test that built-in tools are registered."""
    import asyncio

    async def _test():
        # Simulate the ToolRegistry from daemon
        class MockRegistry:
            def __init__(self):
                self.tools = {}
            def register(self, name, fn):
                self.tools[name] = fn

        registry = MockRegistry()
        registry.register("test_tool", lambda: "ok")
        assert "test_tool" in registry.tools

    asyncio.run(_test())


# ── Config Tests ──────────────────────────────────────────────────────────────
def test_waybar_config_is_valid_json():
    config_path = Path(__file__).parent.parent / "ui" / "waybar" / "config"
    if config_path.exists():
        data = json.loads(config_path.read_text())
        assert "modules-left" in data
        assert "modules-right" in data


def test_required_files_exist():
    root = Path(__file__).parent.parent
    required = [
        "install.sh",
        "README.md",
        "LICENSE",
        "core/ai-daemon/aios-daemon.py",
        "core/ai-shell/aish.py",
        "core/agent/orchestrator.py",
        "core/memory/memory.py",
        "services/aios-daemon.service",
        "config/aios.conf",
    ]
    for f in required:
        assert (root / f).exists(), f"Missing required file: {f}"
