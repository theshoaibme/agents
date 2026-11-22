"""Pages management tools — Facebook/web page metadata via Core API or local stub."""
from __future__ import annotations

from typing import Any, Optional

from tools.ext._http import core_get, core_post


async def pages_list(tenant_id: Optional[str] = None, channel: str = "facebook", **kwargs: Any) -> dict:
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_get(
        "/api/v1/internal/pages",
        headers={"X-Tenant-ID": t},
        params={"channel": channel},
    )
    if live.get("ok"):
        return live
    return {
        "ok": True,
        "stub": True,
        "pages": [
            {"id": "page_demo_1", "name": "Demo Store", "channel": channel, "status": "connected"},
        ],
    }


async def pages_get(page_id: str, tenant_id: Optional[str] = None, **kwargs: Any) -> dict:
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_get(f"/api/v1/internal/pages/{page_id}", headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {
        "ok": True,
        "stub": True,
        "page": {"id": page_id, "name": "Demo Store", "status": "connected", "followers": 0},
    }


async def pages_update(
    page_id: str,
    patch: Optional[dict] = None,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {"ok": False, "needs_confirm": True, "action": "pages_update", "page_id": page_id, "patch": patch or {}}
    t = tenant_id or kwargs.get("tenant_id") or "default"
    body = {"patch": patch or kwargs.get("fields") or {}}
    live = await core_post(f"/api/v1/internal/pages/{page_id}", body, headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "page_id": page_id, "updated": body["patch"]}
