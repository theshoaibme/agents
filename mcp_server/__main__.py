"""Run: python -m mcp_server

Authenticated BMS MCP Stdio Bridge for external clients (Claude, OpenCode, Cursor).
Forwards JSON-RPC calls to Laravel Core `/api/mcp/v1/rpc` with Sanctum Bearer Token
and full RBAC + 5 Permission Modes (strict, auto, turbo, read_only, custom).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BMS_MCP_URL = os.environ.get("BMS_MCP_URL", "http://127.0.0.1:8000/api/v1/mcp/rpc")
BMS_MCP_TOKEN = os.environ.get("BMS_MCP_TOKEN", "")
BMS_MCP_MODE = os.environ.get("BMS_MCP_MODE", "")


def _call_core_rpc(method: str, params: dict[str, Any] | None = None, req_id: int = 1) -> dict[str, Any]:
    if not BMS_MCP_TOKEN:
        raise RuntimeError("BMS_MCP_TOKEN is required to authenticate with the BMS MCP server.")

    payload = json.dumps({
        "jsonrpc": "2.0",
        "id": req_id,
        "method": method,
        "params": params or {},
    }).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": f"Bearer {BMS_MCP_TOKEN}",
    }
    if BMS_MCP_MODE:
        headers["X-MCP-Mode"] = BMS_MCP_MODE

    req = urllib.request.Request(BMS_MCP_URL, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"BMS MCP HTTP {exc.code}: {body}") from exc


async def _run_official() -> None:
    from mcp.server import Server  # type: ignore
    from mcp.server.stdio import stdio_server  # type: ignore
    from mcp import types  # type: ignore

    server = Server("bms-saas-mcp")

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        res = _call_core_rpc("tools/list", {})
        tools = (res.get("result") or {}).get("tools") or []
        return [
            types.Tool(
                name=t["name"],
                description=t.get("description", ""),
                inputSchema=t.get("inputSchema") or {"type": "object", "properties": {}},
            )
            for t in tools
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict | None):
        res = _call_core_rpc("tools/call", {"name": name, "arguments": dict(arguments or {})})
        result_obj = res.get("result") or res.get("error") or res
        return [types.TextContent(type="text", text=json.dumps(result_obj, ensure_ascii=False, indent=2))]

    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    try:
        asyncio.run(_run_official())
    except Exception as e:
        print(json.dumps({"error": str(e), "rpc_url": BMS_MCP_URL}, indent=2))
        sys.exit(1)


if __name__ == "__main__":
    main()
