"""
Spatie permission gate for agent tools — same permission names as Core PortalAgentRbac.

When ctx["permissions"] is present (portal turns), tools that declare a required
permission are refused if that name is missing from the list.
When permissions is absent (None), tools that declare a required permission are
refused (fail-closed), while tools without a required permission run unchanged.

portal_crud resolves permission dynamically from resource + action.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Optional

# Tool name → Spatie permission (must match Core AccessControl / PortalAgentRbac).
TOOL_PERMISSIONS: dict[str, str] = {
    # Agents / platform
    "list_agents": "agents.view",
    "list_system_services": "agents.view",
    "get_finals_overview": "agents.view",
    "route_to_agent": "portal_chat_agent.use",
    # Clients / CRM-ish extracts
    "query_records": "clients.view",
    "extract_data": "clients.view",
    "query_api": "clients.view",
    "propose_entity_create": "clients.create",
    # Billing
    "list_plans": "clients.billing.view",
    "get_subscription": "clients.billing.view",
    "get_credits_balance": "clients.billing.view",
    "check_entitlement": "clients.billing.view",
    "subscribe_plan": "clients.billing.update",
    "generate_invoice": "clients.billing.update",
    # Finance
    "verify_mfs_payment": "finance.view",
    "verify_mfs_trxid": "finance.view",
    "generate_payment_link": "finance.view",
    # Web content
    "pages_list": "web_content.view",
    "pages_get": "web_content.view",
    "pages_update": "web_content.update",
    # Chat / CRM support
    "get_customer_crm": "chats.view",
    "facebook_send_message": "chats.message.create",
    "draft_reply": "chats.view",
    # Destructive / admin
    "sandbox_exec": "agents.update",
    "mcp_call_tool": "agents.update",
    "codemode_run": "agents.update",
    "codemode_status": "agents.view",
    "connections_sync": "agents.update",
    "make_voice_call": "agents.update",
    "call_sim_start": "portal_chat_agent.use",
    "call_sim_utter": "portal_chat_agent.use",
    "call_sim_hangup": "portal_chat_agent.use",
    "prefetch_call_context": "clients.view",
    "local_stt": "portal_chat_agent.use",
    "local_tts": "portal_chat_agent.use",
    "create_lead_entry": "clients.create",
    # Dynamic CRUD — base gate is portal_chat_agent.use; resource perms resolved below
    "portal_capabilities": "portal_chat_agent.use",
}

# Category fallback when tool has no explicit permission in YAML or TOOL_PERMISSIONS.
CATEGORY_PERMISSIONS: dict[str, str] = {
    "billing": "clients.billing.view",
    "finals": "agents.view",
    "finance": "finance.view",
    "crm": "chats.view",
}

_permissions_ctx: ContextVar[Optional[list[str]]] = ContextVar(
    "agent_rbac_permissions", default=None
)


@contextmanager
def permission_scope(permissions: Optional[list[str] | tuple[str, ...] | set[str]]) -> Iterator[None]:
    """Bind effective Spatie permission names for nested tool executes."""
    if permissions is None:
        token = _permissions_ctx.set(None)
    else:
        token = _permissions_ctx.set([str(p) for p in permissions])
    try:
        yield
    finally:
        _permissions_ctx.reset(token)


def current_permissions() -> Optional[list[str]]:
    return _permissions_ctx.get()


def _portal_crud_permission(arguments: Optional[dict[str, Any]]) -> Optional[str]:
    if not arguments:
        return None
    try:
        from tools.ext.portal_crud import permission_for

        return permission_for(
            str(arguments.get("resource") or ""),
            str(arguments.get("action") or ""),
        )
    except Exception:
        return None


def required_permission(
    tool_name: str,
    meta: Optional[dict[str, Any]] = None,
    arguments: Optional[dict[str, Any]] = None,
) -> Optional[str]:
    """Resolve Spatie permission for a tool. None = no gate for this tool."""
    meta = meta or {}
    if tool_name == "portal_crud":
        dyn = _portal_crud_permission(arguments)
        if dyn:
            return dyn
        # Unknown resource/action — let the tool return a structured error
        return None
    explicit = meta.get("permission")
    if explicit is False or explicit == "":
        return None
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    if tool_name in TOOL_PERMISSIONS:
        return TOOL_PERMISSIONS[tool_name]
    category = str(meta.get("category") or "").lower()
    if category in CATEGORY_PERMISSIONS:
        return CATEGORY_PERMISSIONS[category]
    # Destructive tools without a map still need a hard gate when permissions are set
    if meta.get("destructive"):
        return "agents.update"
    return None


def has_permission(permissions: Optional[list[str]], required: Optional[str]) -> bool:
    if required is None:
        return True
    if permissions is None:
        # Fail-closed: unauthenticated / unscoped callers cannot bypass RBAC gates.
        return False
    if "*" in permissions:
        return True
    return required in permissions


def deny_payload(tool_name: str, required: str, reply_lang: str = "en") -> dict[str, Any]:
    """Ask the messaging user for the named Spatie permission — never a soft 'I can't' essay."""
    msgs = {
        "bn": f"এই কাজের জন্য (`{tool_name}`) আপনার `{required}` পারমিশন লাগবে। অ্যাডমিনের কাছ থেকে সেই পারমিশন নিন, তারপর আবার বলুন।",
        "mix": f"`{tool_name}` এর জন্য `{required}` permission লাগবে। Admin থেকে নিন, তারপর আবার ask করুন।",
        "en": f"You need `{required}` for this ({tool_name}). Please get that permission from an admin, then ask me again.",
    }
    msg = msgs.get(reply_lang, msgs["en"])
    return {
        "ok": False,
        "ask_permission": True,
        "rbac_denied": True,
        "status": "rbac_denied",
        "action": tool_name,
        "permission": required,
        "required_permissions": [required],
        "error": msg,
        "message": msg,
        "text": msg,
        "actions": [{"id": "cancel", "label": "Cancel"}],
    }


def check_tool(
    tool_name: str,
    meta: Optional[dict[str, Any]] = None,
    permissions: Optional[list[str]] = None,
    reply_lang: str = "en",
    arguments: Optional[dict[str, Any]] = None,
) -> tuple[bool, Optional[dict[str, Any]]]:
    """
    Returns (allowed, deny_payload_or_None).
    Uses permission_scope when permissions arg is omitted.
    """
    perms = permissions if permissions is not None else current_permissions()
    required = required_permission(tool_name, meta, arguments=arguments)
    if has_permission(perms, required):
        return True, None
    assert required is not None
    return False, deny_payload(tool_name, required, reply_lang=reply_lang)
