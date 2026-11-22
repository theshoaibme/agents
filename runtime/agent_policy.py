"""
Per-agent invoke + command gates from Core agent_policies.

Shape per slug:
  required_permissions: user must have ALL before this agent runs
  command_allowlist: if non-empty, only these tools may run
  command_denylist: always blocked (wins)
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator, Optional

_policy_ctx: ContextVar[Optional[dict[str, Any]]] = ContextVar("agent_policy_active", default=None)
_policies_map_ctx: ContextVar[Optional[dict[str, dict[str, Any]]]] = ContextVar(
    "agent_policies_map", default=None
)
_agent_slug_ctx: ContextVar[Optional[str]] = ContextVar("agent_policy_slug", default=None)


@contextmanager
def policies_scope(
    policies: Optional[dict[str, dict[str, Any]]],
    agent_slug: Optional[str] = None,
) -> Iterator[None]:
    map_tok = _policies_map_ctx.set(policies if isinstance(policies, dict) else None)
    slug_tok = _agent_slug_ctx.set(agent_slug)
    active = None
    if isinstance(policies, dict) and agent_slug and agent_slug in policies:
        active = policies[agent_slug]
    active_tok = _policy_ctx.set(active if isinstance(active, dict) else None)
    try:
        yield
    finally:
        _policy_ctx.reset(active_tok)
        _agent_slug_ctx.reset(slug_tok)
        _policies_map_ctx.reset(map_tok)


def current_policy() -> Optional[dict[str, Any]]:
    return _policy_ctx.get()


def current_agent_slug() -> Optional[str]:
    return _agent_slug_ctx.get()


def policy_for(slug: str, policies: Optional[dict[str, dict[str, Any]]] = None) -> dict[str, Any]:
    m = policies if policies is not None else _policies_map_ctx.get()
    if not isinstance(m, dict):
        return {}
    row = m.get(slug) or {}
    return row if isinstance(row, dict) else {}


def missing_required_permissions(
    permissions: Optional[list[str]],
    required: list[str],
) -> list[str]:
    if not required:
        return []
    if permissions is None:
        # No portal envelope → do not enforce
        return []
    if "*" in permissions:
        return []
    have = set(permissions)
    return [p for p in required if p not in have]


def ask_permission_payload(
    required: list[str],
    reply_lang: str = "en",
    what: str = "this",
) -> dict[str, Any]:
    named = [str(p) for p in required if str(p).strip()]
    if not named:
        named = ["(unknown)"]
    joined = ", ".join(f"`{p}`" for p in named)
    if len(named) == 1:
        msgs = {
            "bn": f"এই কাজের জন্য (`{what}`) আপনার `{named[0]}` পারমিশন লাগবে। অ্যাডমিনের কাছ থেকে সেই পারমিশন নিন, তারপর আবার বলুন।",
            "mix": f"`{what}` এর জন্য `{named[0]}` permission লাগবে। Admin থেকে নিন, তারপর আবার ask করুন।",
            "en": f"You need `{named[0]}` for this ({what}). Please get that permission from an admin, then ask me again.",
        }
    else:
        msgs = {
            "bn": f"এই কাজের জন্য (`{what}`) আপনার এই পারমিশনগুলো লাগবে: {joined}। অ্যাডমিনের কাছ থেকে নিন, তারপর আবার বলুন।",
            "mix": f"`{what}` এর জন্য এই permissions লাগবে: {joined}। Admin থেকে নিন, তারপর আবার ask করুন।",
            "en": f"You need these permissions for this ({what}): {joined}. Please get them from an admin, then ask me again.",
        }
    text = msgs.get(reply_lang, msgs["en"])
    return {
        "ok": False,
        "ask_permission": True,
        "rbac_denied": True,
        "required_permissions": named,
        "permission": named[0],
        "text": text,
        "message": text,
        "output": text,
        "reply": text,
        "actions": [{"id": "cancel", "label": "Cancel"}],
    }


def check_invoke(
    agent_slug: str,
    permissions: Optional[list[str]],
    policies: Optional[dict[str, dict[str, Any]]] = None,
    reply_lang: str = "en",
) -> tuple[bool, Optional[dict[str, Any]]]:
    """Require every required_permissions entry for this agent slug."""
    pol = policy_for(agent_slug, policies)
    required = [str(p) for p in (pol.get("required_permissions") or []) if str(p).strip()]
    missing = missing_required_permissions(permissions, required)
    if not missing:
        return True, None
    return False, ask_permission_payload(missing, reply_lang=reply_lang, what=f"agent:{agent_slug}")


def check_command(
    tool_name: str,
    policy: Optional[dict[str, Any]] = None,
    reply_lang: str = "en",
) -> tuple[bool, Optional[dict[str, Any]]]:
    """
    Denylist always blocks. Non-empty allowlist blocks tools not on the list.
    """
    pol = policy if policy is not None else current_policy()
    if not isinstance(pol, dict):
        return True, None

    deny = [str(x) for x in (pol.get("command_denylist") or []) if str(x).strip()]
    allow = [str(x) for x in (pol.get("command_allowlist") or []) if str(x).strip()]

    if tool_name in deny:
        text = {
            "bn": f"এই এজেন্টে `{tool_name}` কমান্ড ব্লক করা আছে।",
            "mix": f"এই agent-এ `{tool_name}` command block করা আছে।",
            "en": f"`{tool_name}` is blocked for this agent.",
        }.get(reply_lang, f"`{tool_name}` is blocked for this agent.")
        return False, {
            "ok": False,
            "command_denied": True,
            "rbac_denied": True,
            "ask_permission": False,
            "action": tool_name,
            "message": text,
            "text": text,
            "error": text,
        }

    if allow and tool_name not in allow:
        text = {
            "bn": f"এই এজেন্টে `{tool_name}` চালানো যায় না (allowlist)।",
            "mix": f"এই agent-এ `{tool_name}` allowlist-এ নাই।",
            "en": f"`{tool_name}` is not on this agent's command allowlist.",
        }.get(reply_lang, f"`{tool_name}` is not on this agent's command allowlist.")
        return False, {
            "ok": False,
            "command_denied": True,
            "rbac_denied": True,
            "ask_permission": False,
            "action": tool_name,
            "message": text,
            "text": text,
            "error": text,
        }

    return True, None
