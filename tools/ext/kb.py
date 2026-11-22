from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml


async def search_knowledge_base(query: str, tenant_id: Optional[str] = None, limit: int = 5, **kwargs: Any) -> dict:
    """Semantic-ish KB search over local YAML/markdown corpus (jam); Core API when online."""
    from tools.ext._http import core_get

    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_get(
        "/api/v1/internal/kb/search",
        headers={"X-Tenant-ID": t},
        params={"q": query, "limit": limit},
    )
    if live.get("ok"):
        return live

    root = Path(__file__).resolve().parents[2]
    corpus = root / "config" / "sample_data" / "kb.yaml"
    entries = []
    if corpus.exists():
        entries = (yaml.safe_load(corpus.read_text(encoding="utf-8")) or {}).get("articles", [])
    q = (query or "").lower()
    hits = [e for e in entries if q in (e.get("title", "") + " " + e.get("body", "")).lower()]
    return {"ok": True, "stub": True, "query": query, "hits": hits[: int(limit)]}
