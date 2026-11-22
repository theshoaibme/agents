"""Load merged tool catalogs from YAML — single source of truth for names/schemas."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
_CATALOG_FILES = (
    "config/tools_core.yaml",
    "config/tools.yaml",
    "config/tools_ext.yaml",
)


@lru_cache(maxsize=1)
def load_tool_catalog() -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for rel in _CATALOG_FILES:
        path = ROOT / rel
        if not path.exists():
            continue
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        tools = raw.get("tools") or {}
        for name, meta in tools.items():
            if not isinstance(meta, dict):
                continue
            # Later files override earlier on conflict (ext can refine)
            base = dict(merged.get(name) or {})
            base.update(meta)
            base.setdefault("name", name)
            merged[name] = base
    return merged


def clear_catalog_cache() -> None:
    load_tool_catalog.cache_clear()


def schema_for(name: str, meta: dict[str, Any]) -> dict[str, Any]:
    params = meta.get("parameters") or {"type": "object", "additionalProperties": True}
    return {
        "name": name,
        "description": meta.get("description") or f"{meta.get('category', 'tool')} via {meta.get('module')}",
        "parameters": params,
    }
