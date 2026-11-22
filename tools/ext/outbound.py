"""Outbound messaging — POST to Core internal messaging API."""

from __future__ import annotations

import os
from typing import Any, Optional

import httpx

from config import settings


def _base() -> str:
    return (os.getenv("CORE_API_URL") or getattr(settings, "CORE_API_URL", None) or "http://localhost:8000").rstrip(
        "/"
    )


def _token() -> str:
    return os.getenv("INTERNAL_API_TOKEN") or os.getenv("BMS_INTERNAL_TOKEN") or ""


async def send_conversation_message(
    *,
    conversation_id: str,
    channel: str,
    body: str,
    tenant_id: Optional[str] = None,
    meta: Optional[dict] = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Send (or persist) an outbound follow-up on the conversation's channel."""
    url = f"{_base()}/internal/v1/messaging/outbound"
    headers = {"Content-Type": "application/json"}
    token = _token()
    if token:
        headers["X-Internal-Token"] = token
        headers["Authorization"] = f"Bearer {token}"
    payload = {
        "conversation_id": conversation_id,
        "channel": channel or "conversation_origin",
        "body": body,
        "tenant_id": tenant_id or kwargs.get("tenant_id") or "default",
        "direction": "outbound",
        "sender_type": "agent",
        "meta": meta or {"source": "product_inquiry_followup"},
    }
    timeout = float(os.getenv("TOOL_HTTP_TIMEOUT", "15"))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code in (200, 201, 202):
                data = resp.json() if resp.content else {}
                return {
                    "ok": True,
                    "status": resp.status_code,
                    "engine": "core_internal",
                    "queued": resp.status_code == 202,
                    "data": data,
                }
            return {
                "ok": False,
                "status": resp.status_code,
                "error": resp.text[:500],
                "engine": "core_internal",
            }
    except Exception as e:
        return {"ok": False, "error": str(e), "offline": True, "engine": "core_internal"}
