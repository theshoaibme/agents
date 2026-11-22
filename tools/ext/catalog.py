from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def _products() -> list[dict]:
    path = Path(__file__).resolve().parents[2] / "config" / "sample_data" / "catalog.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return list(data.get("products", []))


async def search_catalog(query: str = "", **kwargs: Any) -> dict:
    q = (query or "").lower().strip()
    products = _products()
    if not q:
        return {"ok": True, "products": products}
    hits = [
        p
        for p in products
        if q in p.get("name", "").lower()
        or q in p.get("sku", "").lower()
        or any(q in t for t in p.get("tags", []))
    ]
    return {"ok": True, "query": query, "products": hits}


async def check_availability(query: str = "", **kwargs: Any) -> dict:
    result = await search_catalog(query=query, **kwargs)
    products = result.get("products") or []
    available = [p for p in products if int(p.get("stock", 0)) > 0]
    unavailable = [p for p in products if int(p.get("stock", 0)) <= 0]
    return {
        "ok": True,
        "available": available,
        "unavailable": unavailable,
        "summary": {"available_count": len(available), "unavailable_count": len(unavailable)},
    }
