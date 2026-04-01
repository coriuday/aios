"""
AIOS Tool Registry — loads built-in and plugin tools
"""

import importlib.util
import logging
from pathlib import Path

logger = logging.getLogger("aios.tools")

TOOLS_DIR = Path(__file__).parent / "tools"


def load_plugins(tool_registry) -> int:
    """Load all tool plugins from the tools/ directory."""
    loaded = 0
    if not TOOLS_DIR.exists():
        return 0

    for plugin_file in TOOLS_DIR.glob("*.py"):
        if plugin_file.name.startswith("_"):
            continue
        try:
            spec   = importlib.util.spec_from_file_location(plugin_file.stem, plugin_file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            if hasattr(module, "register"):
                module.register(tool_registry)
                logger.info(f"Loaded tool plugin: {plugin_file.name}")
                loaded += 1
        except Exception as e:
            logger.warning(f"Failed to load plugin {plugin_file.name}: {e}")

    return loaded
