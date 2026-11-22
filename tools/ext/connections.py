"""Integration / channel connection tools."""
from __future__ import annotations

from typing import Any, Optional

from tools.ext._http import core_get, core_post


async def connections_list(tenant_id: Optional[str] = None, **kwargs: Any) -> dict:
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_get("/api/v1/internal/integrations/connections", headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {
        "ok": True,
        "stub": True,
        "connections": [
            {"id": "conn_fb_1", "provider": "facebook", "status": "connected"},
            {"id": "conn_wa_1", "provider": "whatsapp", "status": "disconnected"},
        ],
    }


async def connections_test(connection_id: str, tenant_id: Optional[str] = None, **kwargs: Any) -> dict:
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_post(
        f"/api/v1/internal/integrations/connections/{connection_id}/test",
        {},
        headers={"X-Tenant-ID": t},
    )
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "connection_id": connection_id, "healthy": True, "latency_ms": 12}


async def connections_sync(
    connection_id: str,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {"ok": False, "needs_confirm": True, "action": "connections_sync", "connection_id": connection_id}
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_post(
        f"/api/v1/internal/integrations/connections/{connection_id}/sync",
        {"direction": kwargs.get("direction", "pull")},
        headers={"X-Tenant-ID": t},
    )
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "connection_id": connection_id, "synced": True, "records": 0}
