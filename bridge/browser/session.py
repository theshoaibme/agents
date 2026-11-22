from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from bridge.config_loader import BridgeConfig


@dataclass
class BrowserSession:
    """Playwright-backed WMA browser session (lazy start)."""

    cfg: BridgeConfig
    _playwright: Any = field(default=None, repr=False)
    _browser: Any = field(default=None, repr=False)
    _page: Any = field(default=None, repr=False)

    def _browser_settings(self) -> dict:
        return self.cfg.settings.get("browser", {})

    def _allowed(self, url: str) -> bool:
        allowed = self._browser_settings().get("allowed_domains") or []
        if not allowed:
            return True
        host = urlparse(url).hostname or ""
        return any(host == d or host.endswith("." + d) for d in allowed)

    async def ensure(self) -> None:
        if self._page is not None:
            return
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        headless = bool(self._browser_settings().get("headless", True))
        self._browser = await self._playwright.chromium.launch(headless=headless)
        context = await self._browser.new_context()
        self._page = await context.new_page()
        timeout = int(self._browser_settings().get("default_timeout_ms", 15000))
        self._page.set_default_timeout(timeout)

    async def navigate(self, url: str) -> dict:
        if not self._allowed(url):
            return {"ok": False, "error": "domain_not_allowed", "url": url}
        await self.ensure()
        await self._page.goto(url)
        return {"ok": True, "url": self._page.url, "title": await self._page.title()}

    async def click(self, selector: str, confirmed: bool = False) -> dict:
        if not confirmed:
            return {"ok": False, "needs_confirm": True, "action": "browser_click", "selector": selector}
        await self.ensure()
        await self._page.click(selector)
        return {"ok": True, "selector": selector, "url": self._page.url}

    async def scroll(self, pixels: int = 800) -> dict:
        await self.ensure()
        await self._page.evaluate(f"window.scrollBy(0, {int(pixels)})")
        return {"ok": True, "scrolled": pixels}

    async def extract(self, selector: str = "body") -> dict:
        await self.ensure()
        text = await self._page.locator(selector).inner_text()
        return {"ok": True, "text": text[:4000]}

    async def screenshot(self, path: str = "data/wma_screenshot.png") -> dict:
        await self.ensure()
        out = self.cfg.path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        await self._page.screenshot(path=str(out))
        return {"ok": True, "path": str(out)}

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._page = self._browser = self._playwright = None
