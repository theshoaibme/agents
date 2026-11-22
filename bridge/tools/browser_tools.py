from __future__ import annotations

from typing import Any


async def browser_navigate(ctx: dict[str, Any], url: str) -> dict:
    return await ctx["browser"].navigate(url)


async def browser_click(ctx: dict[str, Any], selector: str, confirmed: bool = False) -> dict:
    return await ctx["browser"].click(selector, confirmed=confirmed)


async def browser_scroll(ctx: dict[str, Any], pixels: int = 800) -> dict:
    return await ctx["browser"].scroll(pixels)


async def browser_extract(ctx: dict[str, Any], selector: str = "body") -> dict:
    return await ctx["browser"].extract(selector)


async def browser_screenshot(ctx: dict[str, Any], path: str = "data/wma_screenshot.png") -> dict:
    return await ctx["browser"].screenshot(path)
