from __future__ import annotations

import inspect
from typing import Any

from tools.catalog import load_tool_catalog


def load_ext_catalog() -> dict[str, dict]:
    """Back-compat: full merged catalog (core + bridge + ext)."""
    return load_tool_catalog()


async def execute_ext_tool(name: str, **kwargs: Any) -> Any:
    from tools.registry import tool_registry

    return await tool_registry.execute_tool(name, kwargs)


def list_ext_tools() -> list[dict]:
    return [
        {
            "name": k,
            "module": v.get("module"),
            "category": v.get("category"),
            "destructive": bool(v.get("destructive")),
            "requires_confirm": bool(v.get("requires_confirm")),
            "description": v.get("description"),
        }
        for k, v in load_tool_catalog().items()
    ]
