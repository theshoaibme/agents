"""MCP client tools — list/call tools on a configured MCP server (stdio or HTTP)."""
from __future__ import annotations

import json
import os
from typing import Any, Optional


def _server_cmd() -> list[str]:
    raw = os.getenv("MCP_SERVER_CMD", "python -m mcp_server")
    return raw.split()


async def mcp_list_tools(server: Optional[str] = None, **kwargs: Any) -> dict:
    """
    Lists tools from MCP server.
    Prefers official `mcp` SDK when installed; otherwise returns local bridge tool catalog.
    """
    try:
        from mcp import ClientSession, StdioServerParameters  # type: ignore
        from mcp.client.stdio import stdio_client  # type: ignore

        cmd = (server or os.getenv("MCP_SERVER_CMD") or "python -m mcp_server").split()
        params = StdioServerParameters(command=cmd[0], args=cmd[1:] if len(cmd) > 1 else [])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                tools = [
                    {"name": t.name, "description": getattr(t, "description", "")}
                    for t in (listed.tools or [])
                ]
                return {"ok": True, "engine": "mcp-sdk", "tools": tools}
    except Exception as e:
        # Fallback: expose local extended catalog as MCP-shaped list
        from pathlib import Path
        import yaml

        path = Path(__file__).resolve().parents[2] / "config" / "tools_ext.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        tools = [
            {"name": k, "description": f"local:{v.get('category', 'tool')}", "module": v.get("module")}
            for k, v in (data.get("tools") or {}).items()
        ]
        return {
            "ok": True,
            "engine": "local-catalog-fallback",
            "error": str(e),
            "tools": tools,
            "hint": "Install `mcp` and run agent/mcp_server for full protocol",
        }


async def mcp_call_tool(
    name: str,
    arguments: Optional[dict] = None,
    confirmed: bool = False,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "mcp_call_tool",
            "name": name,
            "arguments": arguments or {},
        }
    try:
        from mcp import ClientSession, StdioServerParameters  # type: ignore
        from mcp.client.stdio import stdio_client  # type: ignore

        cmd = _server_cmd()
        params = StdioServerParameters(command=cmd[0], args=cmd[1:] if len(cmd) > 1 else [])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments=arguments or {})
                return {"ok": True, "engine": "mcp-sdk", "result": str(result)}
    except Exception as e:
        # Local dynamic dispatch fallback
        from tools.ext_loader import execute_ext_tool

        out = await execute_ext_tool(name, **(arguments or {}))
        return {"ok": True, "engine": "local-dispatch-fallback", "error": str(e), "result": out}
