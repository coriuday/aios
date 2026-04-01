"""
AIOS Tool Plugin — Web Search (via DuckDuckGo, no API key needed)
Uses duckduckgo-search library for full web and news search results.
"""

import asyncio
import logging
import time
from datetime import datetime

logger = logging.getLogger("aios.tools.web_search")


async def web_search(query: str, max_results: int = 5) -> str:
    """Search the web using DuckDuckGo and return formatted results."""
    start = time.time()
    try:
        from duckduckgo_search import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                title = r.get("title", "")
                url = r.get("href", "")
                snippet = r.get("body", "")
                results.append(f"• {title}\n  {url}\n  {snippet[:200]}")

        elapsed = round(time.time() - start, 2)
        header = f"Search results for '{query}' ({len(results)} found, {elapsed}s):"
        return f"{header}\n\n" + "\n\n".join(results) if results else f"No results found for: {query}"

    except ImportError:
        return "Web search unavailable: duckduckgo-search not installed"
    except Exception as e:
        return f"Search error: {e}"


async def web_news(query: str, max_results: int = 5) -> str:
    """Search for recent news articles."""
    try:
        from duckduckgo_search import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.news(query, max_results=max_results):
                title = r.get("title", "")
                url = r.get("url", "")
                source = r.get("source", "")
                date = r.get("date", "")
                results.append(f"• [{source}] {title} ({date})\n  {url}")

        header = f"News results for '{query}' ({len(results)} found):"
        return f"{header}\n\n" + "\n\n".join(results) if results else f"No news found for: {query}"

    except Exception as e:
        return f"News search error: {e}"


def register(tool_registry):
    """Called by AIOS tool registry loader."""
    tool_registry.register("web_search", web_search)
    tool_registry.register("web_news", web_news)
    logger.info("Web search tools registered (DuckDuckGo)")


if __name__ == "__main__":
    result = asyncio.run(web_search("Arch Linux latest news"))
    print(result)
