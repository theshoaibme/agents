"""Stage 2 (fast): direct allowlisted API fetch."""

from __future__ import annotations

from typing import Any

from tools.ext.query import query_api, query_records


async def try_extract(
    path: str | None = None,
    resource: str | None = None,
    method: str = "GET",
    params: dict | None = None,
    filters: dict | None = None,
    body: dict | None = None,
    tenant_id: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    if resource and not path:
        result = await query_records(
            resource=resource,
            filters=filters or params,
            tenant_id=tenant_id,
            limit=int(kwargs.get("limit") or 25),
            **kwargs,
        )
        if result.get("ok") and not result.get("offline"):
            return {"ok": True, "stage": "api_fetch", "engine": "query_records", **result}
        if result.get("stub") and result.get("records") == []:
            return {"ok": False, "stage": "api_fetch", "error": "api_empty_or_offline", "detail": result}
        return {"ok": False, "stage": "api_fetch", "error": "api_miss", "detail": result}

    if not path:
        return {"ok": False, "stage": "api_fetch", "error": "path_or_resource_required"}

    result = await query_api(
        path=path,
        method=method or "GET",
        params=params,
        body=body,
        tenant_id=tenant_id,
        **kwargs,
    )
    if result.get("ok"):
        return {"ok": True, "stage": "api_fetch", "engine": "query_api", **result}
    return {"ok": False, "stage": "api_fetch", "error": result.get("error"), "detail": result}
