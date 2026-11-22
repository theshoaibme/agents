"""Agent tool RBAC: refuse tools when Spatie permission missing from ctx.permissions."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime.rbac_gate import (  # noqa: E402
    check_tool,
    has_permission,
    permission_scope,
    required_permission,
)


def test_required_permission_list_agents():
    assert required_permission("list_agents", {}) == "agents.view"
    assert required_permission("list_agents", {"permission": "agents.view"}) == "agents.view"


def test_yaml_permission_overrides_map():
    assert required_permission("search_catalog", {"permission": "agents.view"}) == "agents.view"
    assert required_permission("search_catalog", {}) is None


def test_destructive_without_map_requires_agents_update():
    assert required_permission("mystery_tool", {"destructive": True}) == "agents.update"


def test_has_permission_none_fails_closed_when_permission_required():
    assert has_permission(None, "agents.view") is False
    assert has_permission(None, None) is True


def test_has_permission_empty_list_denies():
    assert has_permission([], "agents.view") is False


def test_has_permission_allows_when_present():
    assert has_permission(["chats.view", "agents.view"], "agents.view") is True


def test_check_tool_denies_without_agents_view():
    ok, deny = check_tool("list_agents", meta={}, permissions=["chats.view"], reply_lang="en")
    assert ok is False
    assert deny is not None
    assert deny["rbac_denied"] is True
    assert deny.get("ask_permission") is True
    assert deny["permission"] == "agents.view"
    assert "agents.view" in deny["message"]
    assert "admin" in deny["message"].lower()


def test_check_tool_allows_with_agents_view():
    ok, deny = check_tool(
        "list_agents",
        meta={"permission": "agents.view"},
        permissions=["agents.view", "portal_chat_agent.use"],
    )
    assert ok is True
    assert deny is None


def test_permission_scope_binds_registry_check():
    with permission_scope(["chats.view"]):
        ok, deny = check_tool("list_agents", meta={})
        assert ok is False
        assert deny["permission"] == "agents.view"
    with permission_scope(["agents.view"]):
        ok, deny = check_tool("list_agents", meta={})
        assert ok is True


def test_registry_execute_denies_without_permission():
    from tools.registry import tool_registry

    async def _run():
        with permission_scope(["portal_chat_agent.use"]):
            # list_agents may or may not be loaded; use check via execute if present
            if "list_agents" not in tool_registry.list_tools():
                return {"skipped": True}
            return await tool_registry.execute_tool(
                "list_agents",
                {"_reply_lang": "en"},
            )

    result = asyncio.get_event_loop().run_until_complete(_run())
    if result.get("skipped"):
        return
    assert result.get("rbac_denied") is True
    assert result.get("permission") == "agents.view"


def test_registry_execute_allows_with_permission():
    from tools.registry import tool_registry

    async def _run():
        with permission_scope(["agents.view", "portal_chat_agent.use"]):
            if "list_agents" not in tool_registry.list_tools():
                return {"skipped": True}
            return await tool_registry.execute_tool("list_agents", {})

    result = asyncio.get_event_loop().run_until_complete(_run())
    if result.get("skipped"):
        return
    assert result.get("rbac_denied") is not True
