#!/usr/bin/env python3
"""
AIOS Browser Automation Engine
Controls a real browser for web tasks: browsing, scraping, form filling, screenshots.

Uses Playwright for reliable browser automation.
Supports both headless and headed modes.
"""

import asyncio
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("aios.browser")

AIOS_DIR = Path(os.environ.get("AIOS_DIR", Path.home() / ".aios"))
BROWSER_DIR = AIOS_DIR / "browser"
BROWSER_DIR.mkdir(parents=True, exist_ok=True)


class BrowserEngine:
    """
    Playwright-based browser automation for AIOS.
    Provides: navigate, extract content, fill forms, click, screenshot, scrape.
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self._browser = None
        self._context = None
        self._page = None
        self._connected = False

    async def start(self):
        """Launch the browser."""
        try:
            from playwright.async_api import async_playwright
            self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.launch(
                headless=self.headless,
                args=["--disable-blink-features=AutomationControlled"],
            )
            self._context = await self._browser.new_context(
                viewport={"width": 1280, "height": 720},
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
            )
            self._page = await self._context.new_page()
            self._connected = True
            logger.info("Browser engine started")
            return True
        except Exception as e:
            logger.warning(f"Browser engine failed to start: {e}")
            return False

    async def navigate(self, url: str, wait_until: str = "domcontentloaded") -> dict:
        """Navigate to a URL and return page info."""
        if not self._connected:
            return {"error": "Browser not started"}

        try:
            await self._page.goto(url, wait_until=wait_until, timeout=30000)
            title = await self._page.title()
            page_url = self._page.url
            return {
                "url": page_url,
                "title": title,
                "status": "ok",
            }
        except Exception as e:
            return {"error": f"Navigation failed: {e}"}

    async def get_content(self, selector: str = None) -> str:
        """Extract text content from the page."""
        if not self._connected:
            return "Browser not started"

        try:
            if selector:
                element = await self._page.query_selector(selector)
                if element:
                    return await element.inner_text()
                return f"Element not found: {selector}"
            return await self._page.inner_text("body")
        except Exception as e:
            return f"Content extraction error: {e}"

    async def get_markdown(self) -> str:
        """Extract page content as markdown."""
        if not self._connected:
            return "Browser not started"

        try:
            content = await self._page.evaluate("""() => {
                const elements = document.querySelectorAll('h1, h2, h3, h4, h5, h6, p, li, a, blockquote, pre, code');
                let md = '';
                elements.forEach(el => {
                    const tag = el.tagName.toLowerCase();
                    const text = el.innerText.trim();
                    if (!text) return;
                    if (tag.startsWith('h')) {
                        const level = parseInt(tag[1]);
                        md += '\\n' + '#'.repeat(level) + ' ' + text + '\\n';
                    } else if (tag === 'p') {
                        md += '\\n' + text + '\\n';
                    } else if (tag === 'li') {
                        md += '- ' + text + '\\n';
                    } else if (tag === 'a') {
                        md += '[' + text + '](' + el.href + ') ';
                    } else if (tag === 'blockquote') {
                        md += '> ' + text + '\\n';
                    } else if (tag === 'pre' || tag === 'code') {
                        md += '\\n```\\n' + text + '\\n```\\n';
                    }
                });
                return md.substring(0, 8000);
            }""")
            return content or "No content found"
        except Exception as e:
            return f"Markdown extraction error: {e}"

    async def get_links(self) -> list[dict]:
        """Extract all links from the page."""
        if not self._connected:
            return []

        try:
            links = await self._page.evaluate("""() => {
                return Array.from(document.querySelectorAll('a[href]')).map(a => ({
                    text: a.innerText.trim().substring(0, 100),
                    url: a.href
                })).filter(l => l.text && l.url.startsWith('http'));
            }""")
            return links[:50]
        except Exception:
            return []

    async def fill_form(self, selector: str, value: str) -> str:
        """Fill a form field."""
        if not self._connected:
            return "Browser not started"

        try:
            await self._page.fill(selector, value)
            return f"Filled {selector} with {value[:50]}..."
        except Exception as e:
            return f"Form fill error: {e}"

    async def click(self, selector: str) -> str:
        """Click an element."""
        if not self._connected:
            return "Browser not started"

        try:
            await self._page.click(selector)
            await self._page.wait_for_load_state("domcontentloaded", timeout=10000)
            return f"Clicked {selector}"
        except Exception as e:
            return f"Click error: {e}"

    async def screenshot(self, path: str = None) -> str:
        """Take a screenshot of the current page."""
        if not self._connected:
            return "Browser not started"

        if not path:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = str(BROWSER_DIR / f"screenshot_{ts}.png")

        try:
            await self._page.screenshot(path=path, full_page=True)
            return path
        except Exception as e:
            return f"Screenshot error: {e}"

    async def scrape_page(self, url: str) -> dict:
        """Navigate to URL and extract structured content."""
        nav_result = await self.navigate(url)
        if "error" in nav_result:
            return nav_result

        content = await self.get_markdown()
        links = await self.get_links()
        title = nav_result.get("title", "")

        return {
            "url": nav_result.get("url", url),
            "title": title,
            "content": content[:4000],
            "links": links[:20],
            "link_count": len(links),
        }

    async def search_and_scrape(self, query: str) -> list[dict]:
        """Search DuckDuckGo and scrape top results."""
        search_url = f"https://html.duckduckgo.com/html/?q={query.replace(' ', '+')}"
        nav_result = await self.navigate(search_url)
        if "error" in nav_result:
            return [{"error": nav_result["error"]}]

        results = []
        try:
            result_elements = await self._page.query_selector_all(".result")
            for el in result_elements[:5]:
                title_el = await el.query_selector(".result__a")
                snippet_el = await el.query_selector(".result__snippet")
                if title_el:
                    title = await title_el.inner_text()
                    url = await title_el.get_attribute("href")
                    snippet = await snippet_el.inner_text() if snippet_el else ""
                    results.append({
                        "title": title,
                        "url": url,
                        "snippet": snippet[:200],
                    })
        except Exception as e:
            logger.warning(f"Search scrape error: {e}")

        return results

    async def close(self):
        """Close the browser."""
        if self._browser:
            await self._browser.close()
        if hasattr(self, "_pw"):
            await self._pw.stop()
        self._connected = False
        logger.info("Browser engine closed")

    @property
    def is_connected(self) -> bool:
        return self._connected

    def status(self) -> dict:
        return {
            "connected": self._connected,
            "headless": self.headless,
            "url": self._page.url if self._page else None,
            "title": self._page.title() if self._page else None,
        }
