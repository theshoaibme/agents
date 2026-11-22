"""Cloudflare Code Mode bridge — orchestrate BMS MCP tools via sandboxed JS plans.

Feature-flagged via Core CODEMODE_ENABLED. Default agent tool loops are unchanged;
this tool is additive and only used when the model/agent opts into codemode_run.
"""

from __future__ import annotations

import os
from typing import Any, Optional

from tools.ext._http import core_get, core_post


def _token() -> str:
    return (
        os.getenv("INTERNAL_API_TOKEN")
        or os.getenv("BMS_INTERNAL_TOKEN")
        or os.getenv("INTERNAL_SERVICE_TOKEN")
        or ""
    )


def _headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    token = _token()
    if token:
        headers["X-Internal-Token"] = token
    return headers


def _envelope_user_id(kwargs: dict[str, Any]) -> Optional[int]:
    for key in ("user_id", "_user_id", "actor_user_id"):
        val = kwargs.get(key)
        if val is not None:
            try:
                return int(val)
            except (TypeError, ValueError):
                pass
    envelope = kwargs.get("_envelope") or kwargs.get("envelope") or {}
    if isinstance(envelope, dict):
        for key in ("user_id", "actor_id", "id"):
            val = envelope.get(key)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    pass
        user = envelope.get("user")
        if isinstance(user, dict) and user.get("id") is not None:
            try:
                return int(user["id"])
            except (TypeError, ValueError):
                pass
    return None


def _client_id(kwargs: dict[str, Any]) -> Any:
    return kwargs.get("client_id") or kwargs.get("_client_id") or None


async def codemode_status(**kwargs: Any) -> dict[str, Any]:
    res = await core_get("/api/internal/v1/ai/codemode/status", headers=_headers())
    if not res.get("ok"):
        return {"ok": False, "enabled": False, "error": res.get("error") or res.get("status")}
    data = res.get("data") or {}
    return {"ok": True, **data}


async def codemode_run(
    code: str,
    confirmed: bool = False,
    session_id: Optional[str] = None,
    mcp_token: Optional[str] = None,
    correlation_id: Optional[str] = None,
    agent_slug: Optional[str] = None,
    permission_mode: Optional[str] = None,
    confirmation_token: Optional[str] = None,
    execution_id: Optional[str] = None,
    seq: Optional[int] = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """
    Execute a JS orchestration plan against BMS MCP inside Cloudflare Code Mode.

    First call without confirmed=True returns needs_confirm (HITL) unless the
    execution completes as read-only. Resume pauses with confirmation_token.
    """
    status = await codemode_status(**kwargs)
    if not status.get("enabled"):
        return {
            "ok": False,
            "error": "codemode_disabled",
            "hint": "Set CODEMODE_ENABLED=true on Core and deploy workers/bms-codemode.",
        }

    user_id = _envelope_user_id(kwargs)
    if not user_id:
        return {"ok": False, "error": "user_id_required"}

    # Create or reuse session
    session: dict[str, Any]
    if session_id and mcp_token:
        session = {
            "session_id": session_id,
            "mcp_token": mcp_token,
            "correlation_id": correlation_id,
        }
    else:
        created = await core_post(
            "/api/internal/v1/ai/codemode/session",
            {
                "user_id": user_id,
                "client_id": _client_id(kwargs),
                "correlation_id": correlation_id,
                "agent_slug": agent_slug or kwargs.get("agent_slug"),
                "permission_mode": permission_mode,
            },
            headers=_headers(),
        )
        if not created.get("ok"):
            return {
                "ok": False,
                "error": "session_create_failed",
                "detail": created.get("error") or created.get("data"),
            }
        session = created.get("data") or {}
        session_id = session.get("session_id")
        mcp_token = session.get("mcp_token")
        correlation_id = session.get("correlation_id")

    # Resume after HITL approval
    if confirmation_token and execution_id is not None and seq is not None:
        if not confirmed:
            return {
                "ok": False,
                "needs_confirm": True,
                "action": "codemode_run",
                "execution_id": execution_id,
                "seq": seq,
                "confirmation_token": confirmation_token,
                "session_id": session_id,
                "mcp_token": mcp_token,
                "code": code,
            }
        resumed = await core_post(
            "/api/internal/v1/ai/codemode/approve",
            {
                "session_id": session_id,
                "execution_id": execution_id,
                "seq": seq,
                "confirmation_token": confirmation_token,
                "mcp_token": mcp_token,
            },
            headers=_headers(),
        )
        data = resumed.get("data") if resumed.get("ok") else resumed.get("data") or {"error": resumed.get("error")}
        return _normalize_result(data, session_id, mcp_token, code)

    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "codemode_run",
            "code_preview": (code or "")[:400],
            "session_id": session_id,
            "mcp_token": mcp_token,
            "correlation_id": correlation_id,
            "message": "Confirm to run this Code Mode plan against BMS MCP tools.",
        }

    run = await core_post(
        "/api/internal/v1/ai/codemode/run",
        {
            "session_id": session_id,
            "code": code,
            "correlation_id": correlation_id,
            "mcp_token": mcp_token,
        },
        headers=_headers(),
    )
    data = run.get("data") if run.get("ok") else (run.get("data") or {"status": "error", "error": run.get("error")})
    return _normalize_result(data, session_id, mcp_token, code)


def _normalize_result(
    data: Any,
    session_id: Optional[str],
    mcp_token: Optional[str],
    code: str,
) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {"ok": False, "error": "invalid_codemode_response", "raw": data}

    status = data.get("status")
    if status == "paused" or data.get("needs_confirm"):
        tickets = data.get("confirmation_tickets") or []
        first = tickets[0] if tickets else {}
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "codemode_run",
            "status": "paused",
            "execution_id": data.get("executionId") or first.get("execution_id"),
            "seq": first.get("seq"),
            "confirmation_token": first.get("confirmation_token"),
            "pending": data.get("pending"),
            "confirmation_tickets": tickets,
            "session_id": session_id,
            "mcp_token": mcp_token,
            "code": code,
            "logs": data.get("logs"),
        }

    if status == "completed":
        return {
            "ok": True,
            "status": "completed",
            "execution_id": data.get("executionId"),
            "result": data.get("result"),
            "logs": data.get("logs"),
            "session_id": session_id,
        }

    return {
        "ok": False,
        "status": status or "error",
        "error": data.get("error") or data.get("message") or "codemode_failed",
        "execution_id": data.get("executionId"),
        "logs": data.get("logs"),
        "session_id": session_id,
    }
