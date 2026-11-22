"""Dynamic portal CRUD — one tool for every registered resource the sender may touch."""

from __future__ import annotations

import os
from typing import Any, Optional

from tools.ext._http import core_post, core_get

# Mirror of Core PortalDynamicCrudService::RESOURCES — gate before HTTP.
RESOURCE_PERMISSIONS: dict[str, dict[str, str]] = {
    "roles": {
        "list": "roles.view",
        "get": "roles.view",
        "create": "roles.create",
        "update": "roles.update",
        "delete": "roles.delete",
        "sync_permissions": "roles.permissions.update",
    },
    "clients": {
        "list": "clients.view",
        "get": "clients.view",
        "create": "clients.create",
        "update": "clients.update",
        "delete": "clients.delete",
    },
    "agents": {
        "list": "agents.view",
        "get": "agents.view",
        "update": "agents.update",
    },
}

DESTRUCTIVE_ACTIONS = frozenset({"create", "update", "delete", "sync_permissions"})


def permission_for(resource: str, action: str) -> Optional[str]:
    res = (resource or "").strip().lower()
    act = (action or "").strip().lower()
    return RESOURCE_PERMISSIONS.get(res, {}).get(act)


def _token() -> str:
    return os.getenv("INTERNAL_API_TOKEN") or os.getenv("BMS_INTERNAL_TOKEN") or os.getenv("INTERNAL_SERVICE_TOKEN") or ""


def _headers(tenant_id: Optional[str], user_id: Optional[Any]) -> dict[str, str]:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    token = _token()
    if token:
        headers["X-Internal-Token"] = token
        headers["Authorization"] = f"Bearer {token}"
    if tenant_id:
        headers["X-Tenant-ID"] = str(tenant_id)
    if user_id is not None and str(user_id) != "":
        headers["X-User-ID"] = str(user_id)
    return headers


def _ask_permission(required: str, reply_lang: str, what: str) -> dict[str, Any]:
    msgs = {
        "bn": f"এই কাজের জন্য (`{what}`) আপনার `{required}` পারমিশন লাগবে। অ্যাডমিনের কাছ থেকে সেই পারমিশন নিন, তারপর আবার বলুন।",
        "mix": f"`{what}` এর জন্য `{required}` permission লাগবে। Admin থেকে নিন, তারপর আবার ask করুন।",
        "en": f"You need `{required}` for this ({what}). Please get that permission from an admin, then ask me again.",
    }
    text = msgs.get(reply_lang, msgs["en"])
    return {
        "ok": False,
        "ask_permission": True,
        "rbac_denied": True,
        "required_permissions": [required],
        "permission": required,
        "text": text,
        "message": text,
        "actions": [{"id": "cancel", "label": "Cancel"}],
    }


def _needs_confirm(resource: str, action: str, payload: dict, id_val: Any, required: str) -> dict[str, Any]:
    return {
        "ok": False,
        "needs_confirm": True,
        "resource": resource,
        "action": action,
        "id": id_val,
        "payload": payload,
        "permission": required,
        "message": f"Confirm {action} on {resource}" + (f" #{id_val}" if id_val is not None else "") + "?",
        "actions": [
            {
                "id": "yes",
                "label": "Yes",
                "payload": {
                    "confirm": True,
                    "resource": resource,
                    "action": action,
                    "id": id_val,
                    "payload": payload,
                },
            },
            {"id": "no", "label": "No", "payload": {"confirm": False}},
        ],
    }


async def portal_crud(
    resource: str,
    action: str,
    payload: Optional[dict] = None,
    id: Any = None,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    user_id: Optional[Any] = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """
    CRUD any registered portal resource the messaging user is allowed to touch.
    Gate: Spatie permission for resource+action; destructive ops need confirmed=true.
    """
    res = (resource or "").strip().lower()
    act = (action or "").strip().lower()
    body_payload = payload if isinstance(payload, dict) else {}
    reply_lang = str(kwargs.get("_reply_lang") or kwargs.get("reply_lang") or "en")
    uid = user_id if user_id is not None else kwargs.get("_user_id") or kwargs.get("user_id")
    tid = tenant_id or kwargs.get("_tenant_id") or kwargs.get("tenant_id") or "default"

    # confirmed=True only from UI Yes chip — ignore LLM `confirmed` arg alone
    confirmed = False
    client_action = kwargs.get("client_action") or kwargs.get("_client_action")
    if isinstance(client_action, dict):
        cap = client_action.get("payload") if isinstance(client_action.get("payload"), dict) else client_action
        if cap.get("confirm") is True or str(client_action.get("id") or "").lower() in ("yes", "confirm"):
            confirmed = True
            res = str(cap.get("resource") or res).strip().lower() or res
            act = str(cap.get("action") or act).strip().lower() or act
            if "id" in cap and cap.get("id") is not None:
                id = cap.get("id")
            if isinstance(cap.get("payload"), dict):
                body_payload = cap["payload"]

    required = permission_for(res, act)
    if required is None:
        known = sorted(RESOURCE_PERMISSIONS.keys())
        return {
            "ok": False,
            "error": "unknown_resource_or_action",
            "message": f"Unknown resource/action \"{res}.{act}\". Resources: {', '.join(known)}.",
            "resources": known,
            "actions": list(RESOURCE_PERMISSIONS.get(res, {}).keys()),
        }

    # Prefer explicit permissions from kwargs / scope (registry also gates)
    perms = kwargs.get("_permissions")
    if isinstance(perms, (list, tuple, set)) and "*" not in perms and required not in perms:
        return _ask_permission(required, reply_lang, f"{act} {res}")

    if act in DESTRUCTIVE_ACTIONS and not confirmed:
        return _needs_confirm(res, act, body_payload, id, required)

    headers = _headers(str(tid) if tid else None, uid)
    if "X-User-ID" not in headers:
        return {
            "ok": False,
            "error": "missing_user",
            "message": "Messaging user id is required for portal_crud (X-User-ID).",
        }

    live = await core_post(
        "/api/internal/v1/portal/crud",
        {
            "resource": res,
            "action": act,
            "id": id,
            "payload": body_payload,
            "confirmed": True,
        },
        headers=headers,
    )

    data = live.get("data") if isinstance(live.get("data"), dict) else None
    if data is not None:
        if data.get("rbac_denied"):
            perm = str(data.get("permission") or required)
            return _ask_permission(perm, reply_lang, f"{act} {res}")
        if live.get("ok") or data.get("ok") is True or data.get("needs_confirm"):
            return data

    status = live.get("status")
    err = live.get("error") or "portal_crud failed"
    if status == 403:
        return _ask_permission(required, reply_lang, f"{act} {res}")
    if data is not None:
        return data
    return {"ok": False, "status": status, "error": err, "offline": live.get("offline", False)}


async def portal_capabilities(
    tenant_id: Optional[str] = None,
    user_id: Optional[Any] = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """List CRUD operations the messaging user may perform."""
    uid = user_id if user_id is not None else kwargs.get("_user_id") or kwargs.get("user_id")
    tid = tenant_id or kwargs.get("_tenant_id") or kwargs.get("tenant_id") or "default"
    headers = _headers(str(tid) if tid else None, uid)
    live = await core_get("/api/internal/v1/portal/capabilities", headers=headers)
    if live.get("ok"):
        return live.get("data") if isinstance(live.get("data"), dict) else live
    return {"ok": False, "error": live.get("error"), "status": live.get("status")}
