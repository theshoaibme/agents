"""portal_crud gates + per-agent required_permissions / command lists + ask_permission."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime.agent_policy import (  # noqa: E402
    check_command,
    check_invoke,
    policies_scope,
)
from runtime.rbac_gate import check_tool, permission_scope, required_permission  # noqa: E402
from tools.ext.portal_crud import permission_for, portal_crud  # noqa: E402


def test_permission_for_roles_create():
    assert permission_for("roles", "create") == "roles.create"
    assert permission_for("roles", "sync_permissions") == "roles.permissions.update"
    assert permission_for("nope", "list") is None


def test_required_permission_portal_crud_dynamic():
    assert (
        required_permission(
            "portal_crud",
            meta={},
            arguments={"resource": "roles", "action": "create"},
        )
        == "roles.create"
    )


def test_check_tool_portal_crud_asks_for_permission():
    ok, deny = check_tool(
        "portal_crud",
        meta={},
        permissions=["portal_chat_agent.use", "chats.view"],
        reply_lang="en",
        arguments={"resource": "roles", "action": "create"},
    )
    assert ok is False
    assert deny is not None
    assert deny["ask_permission"] is True
    assert deny["permission"] == "roles.create"
    assert "roles.create" in deny["message"]
    assert "admin" in deny["message"].lower()


def test_check_tool_portal_crud_allows_with_permission():
    ok, deny = check_tool(
        "portal_crud",
        meta={},
        permissions=["roles.create", "portal_chat_agent.use"],
        arguments={"resource": "roles", "action": "create"},
    )
    assert ok is True
    assert deny is None


def test_invoke_missing_required_permissions_asks_user():
    ok, ask = check_invoke(
        "sales",
        permissions=["portal_chat_agent.use"],
        policies={"sales": {"required_permissions": ["agents.view", "clients.view"]}},
        reply_lang="en",
    )
    assert ok is False
    assert ask is not None
    assert ask["ask_permission"] is True
    assert set(ask["required_permissions"]) == {"agents.view", "clients.view"}
    assert "agents.view" in ask["text"]


def test_invoke_ok_when_required_present():
    ok, ask = check_invoke(
        "sales",
        permissions=["agents.view", "clients.view", "portal_chat_agent.use"],
        policies={"sales": {"required_permissions": ["agents.view"]}},
    )
    assert ok is True
    assert ask is None


def test_command_denylist_blocks():
    ok, deny = check_command(
        "sandbox_exec",
        policy={"command_denylist": ["sandbox_exec"], "command_allowlist": []},
        reply_lang="en",
    )
    assert ok is False
    assert deny["command_denied"] is True


def test_command_allowlist_blocks_non_listed():
    ok, deny = check_command(
        "mcp_call_tool",
        policy={"command_allowlist": ["portal_crud", "search_catalog"], "command_denylist": []},
        reply_lang="en",
    )
    assert ok is False
    assert deny["command_denied"] is True


def test_command_allowlist_allows_listed():
    ok, deny = check_command(
        "portal_crud",
        policy={"command_allowlist": ["portal_crud"], "command_denylist": []},
    )
    assert ok is True
    assert deny is None


def test_registry_command_denylist_via_scope():
    from tools.registry import tool_registry

    async def _run():
        with permission_scope(["agents.update", "portal_chat_agent.use"]):
            with policies_scope(
                {"sales": {"command_denylist": ["sandbox_exec"], "command_allowlist": []}},
                agent_slug="sales",
            ):
                if "sandbox_exec" not in tool_registry.list_tools():
                    return {"skipped": True}
                return await tool_registry.execute_tool("sandbox_exec", {"_reply_lang": "en"})

    result = asyncio.get_event_loop().run_until_complete(_run())
    if result.get("skipped"):
        return
    assert result.get("command_denied") is True


def test_portal_crud_needs_confirm_without_confirmed():
    async def _run():
        with permission_scope(["roles.create"]):
            return await portal_crud(
                resource="roles",
                action="create",
                payload={"name": "dev", "permissions": ["*"]},
                confirmed=False,
                user_id=1,
                tenant_id="t1",
                _reply_lang="en",
                _permissions=["roles.create"],
            )

    result = asyncio.get_event_loop().run_until_complete(_run())
    assert result.get("needs_confirm") is True
    assert result.get("actions")
    assert any(a.get("id") == "yes" for a in result["actions"])


def test_portal_crud_posts_when_confirmed():
    async def _run():
        with patch(
            "tools.ext.portal_crud.core_post",
            new_callable=AsyncMock,
            return_value={
                "ok": True,
                "status": 200,
                "data": {
                    "ok": True,
                    "resource": "roles",
                    "action": "create",
                    "message": 'Role "dev" created with 1 permissions.',
                    "row": {"id": 9, "name": "dev"},
                },
            },
        ) as mocked:
            out = await portal_crud(
                resource="roles",
                action="create",
                payload={"name": "dev"},
                user_id=42,
                tenant_id="tenant-a",
                _reply_lang="en",
                _permissions=["roles.create"],
                _client_action={
                    "id": "yes",
                    "payload": {
                        "confirm": True,
                        "resource": "roles",
                        "action": "create",
                        "payload": {"name": "dev"},
                    },
                },
            )
            mocked.assert_awaited()
            call_kwargs = mocked.await_args
            assert call_kwargs.args[0] == "/api/internal/v1/portal/crud"
            headers = call_kwargs.args[2] if len(call_kwargs.args) > 2 else call_kwargs.kwargs.get("headers")
            assert headers["X-User-ID"] == "42"
            assert headers["X-Tenant-ID"] == "tenant-a"
            return out

    result = asyncio.get_event_loop().run_until_complete(_run())
    assert result.get("ok") is True
    assert result.get("row", {}).get("name") == "dev"


def test_portal_crud_ignores_llm_confirmed_without_client_action():
    async def _run():
        return await portal_crud(
            resource="roles",
            action="delete",
            id=1,
            confirmed=True,
            user_id=1,
            _reply_lang="en",
            _permissions=["roles.delete"],
        )

    result = asyncio.get_event_loop().run_until_complete(_run())
    assert result.get("needs_confirm") is True


def test_portal_crud_asks_when_local_perms_missing():
    async def _run():
        return await portal_crud(
            resource="roles",
            action="create",
            payload={"name": "dev"},
            user_id=1,
            _reply_lang="en",
            _permissions=["chats.view"],
            _client_action={"id": "yes", "payload": {"confirm": True, "resource": "roles", "action": "create", "payload": {"name": "dev"}}},
        )

    result = asyncio.get_event_loop().run_until_complete(_run())
    assert result.get("ask_permission") is True
    assert result.get("permission") == "roles.create"
