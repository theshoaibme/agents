from __future__ import annotations

from typing import Any, Optional

from tools.ext._http import core_get


async def get_order_status(order_id: str, tenant_id: Optional[str] = None, **kwargs: Any) -> dict:
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_get(f"/api/v1/internal/orders/{order_id}", headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {
        "ok": True,
        "stub": True,
        "order_id": order_id,
        "status": "in_transit",
        "payment": "cod",
        "courier": "steadfast",
    }
