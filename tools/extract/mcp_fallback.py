"""Stage 3 (fallback only): MCP after db_readonly + api_fetch miss."""

from __future__ import annotations

from typing import Any

from tools.ext import mcp_client


async def try_extract(
    mcp_tool: str | None = None,
    name: str | None = None,
    arguments: dict | None = None,
    confirmed: bool = True,
    **kwargs: Any,
) -> dict[str, Any]:
    tool = mcp_tool or name or kwargs.get("tool")
    if not tool:
        return {"ok": False, "stage": "mcp", "error": "mcp_tool_required_for_fallback"}

    args = dict(arguments or {})
    # Pass through common extract fields
    for k in ("resource", "path", "query_name", "params", "filters", "tenant_id"):
        if k in kwargs and k not in args:
            args[k] = kwargs[k]

    result = await mcp_client.mcp_call_tool(name=tool, arguments=args, confirmed=confirmed)
    if result.get("needs_confirm"):
        return {"ok": False, "stage": "mcp", **result}
    if result.get("ok"):
        return {"ok": True, "stage": "mcp", "engine": result.get("engine"), "fallback": True, **result}
    return {"ok": False, "stage": "mcp", "fallback": True, "error": result.get("error"), "detail": result}
