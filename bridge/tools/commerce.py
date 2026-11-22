from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def _catalog(ctx: dict[str, Any]) -> list[dict]:
    tools = ctx["config"].tools.get("tools", {})
    meta = tools.get("search_catalog", {})
    rel = meta.get("data_file", "config/sample_data/catalog.yaml")
    path = ctx["config"].path(rel)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("products", []))


def search_catalog(ctx: dict[str, Any], query: str = "") -> dict:
    q = (query or "").lower().strip()
    products = _catalog(ctx)
    if not q:
        return {"products": products}
    hits = [
        p
        for p in products
        if q in p.get("name", "").lower()
        or q in p.get("sku", "").lower()
        or any(q in t for t in p.get("tags", []))
    ]
    return {"products": hits, "query": query}


def check_availability(ctx: dict[str, Any], query: str = "") -> dict:
    result = search_catalog(ctx, query)
    available = [p for p in result["products"] if int(p.get("stock", 0)) > 0]
    unavailable = [p for p in result["products"] if int(p.get("stock", 0)) <= 0]
    return {
        "available": available,
        "unavailable": unavailable,
        "summary": {
            "available_count": len(available),
            "unavailable_count": len(unavailable),
        },
    }
