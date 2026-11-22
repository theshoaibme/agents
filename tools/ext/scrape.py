"""URL scraping via httpx + stdlib HTML parser (Playwright optional for JS pages)."""
from __future__ import annotations

import os
import re
from html.parser import HTMLParser
from typing import Any, Optional
from urllib.parse import urlparse

import httpx


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            t = data.strip()
            if t:
                self._chunks.append(t)

    def text(self) -> str:
        return "\n".join(self._chunks)


def _allowed(url: str) -> bool:
    raw = os.getenv("SCRAPE_ALLOWED_DOMAINS", "").strip()
    if not raw:
        return True
    host = urlparse(url).hostname or ""
    allowed = [d.strip() for d in raw.split(",") if d.strip()]
    return any(host == d or host.endswith("." + d) for d in allowed)


async def scrape_url(url: str, max_chars: int = 8000, **kwargs: Any) -> dict:
    if not _allowed(url):
        return {"ok": False, "error": "domain_not_allowed", "url": url}
    use_browser = bool(kwargs.get("js") or os.getenv("SCRAPE_USE_PLAYWRIGHT") == "1")
    if use_browser:
        try:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=20000)
                html = await page.content()
                title = await page.title()
                await browser.close()
            parser = _TextExtractor()
            parser.feed(html)
            text = parser.text()[: int(max_chars)]
            return {"ok": True, "url": url, "title": title, "engine": "playwright", "text": text}
        except Exception as e:
            return {"ok": False, "error": str(e), "engine": "playwright"}

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": os.getenv("SCRAPE_UA", "BMS-AgentScraper/1.0")})
            resp.raise_for_status()
            html = resp.text
        parser = _TextExtractor()
        parser.feed(html)
        title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""
        return {
            "ok": True,
            "url": str(resp.url),
            "title": title,
            "engine": "httpx+html.parser",
            "text": parser.text()[: int(max_chars)],
            "status": resp.status_code,
        }
    except Exception as e:
        return {"ok": False, "error": str(e), "url": url}


async def scrape_extract(url: str, selector: Optional[str] = None, pattern: Optional[str] = None, **kwargs: Any) -> dict:
    base = await scrape_url(url, **kwargs)
    if not base.get("ok"):
        return base
    text = base.get("text") or ""
    if pattern:
        matches = re.findall(pattern, text)
        return {**base, "matches": matches[:50], "selector": selector}
    if selector:
        # Without full CSS engine in jam: return keyword window around selector token
        idx = text.lower().find(selector.lower())
        snippet = text[max(0, idx) : max(0, idx) + 500] if idx >= 0 else ""
        return {**base, "snippet": snippet, "selector": selector}
    return base
