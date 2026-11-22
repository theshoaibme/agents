"""Generic querying — allowlisted Core API GET/POST shaped queries (no raw SQL)."""
from __future__ import annotations

import os
from typing import Any, Optional

from tools.ext._http import core_get, core_post

# Comma-separated path prefixes allowed for query_api
_DEFAULT_ALLOW = "/api/v1/internal/,/portal/api/"


def _allowed_path(path: str) -> bool:
    allow = os.getenv("QUERY_PATH_ALLOWLIST", _DEFAULT_ALLOW)
    prefixes = [p.strip() for p in allow.split(",") if p.strip()]
    return any(path.startswith(p) for p in prefixes)


async def query_api(
    path: str,
    method: str = "GET",
    params: Optional[dict] = None,
    body: Optional[dict] = None,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not path.startswith("/"):
        path = "/" + path
    if not _allowed_path(path):
        return {"ok": False, "error": "path_not_allowlisted", "path": path}
    headers = {"X-Tenant-ID": tenant_id or kwargs.get("tenant_id") or "default"}
    method = method.upper()
    if method == "GET":
        return await core_get(path, headers=headers, params=params or {})
    if method == "POST":
        return await core_post(path, body or {}, headers=headers)
    return {"ok": False, "error": "method_not_allowed", "method": method}


async def query_records(
    resource: str,
    filters: Optional[dict] = None,
    tenant_id: Optional[str] = None,
    limit: int = 25,
    **kwargs: Any,
) -> dict:
    """Named resource query mapped via env QUERY_RESOURCE_MAP=json or defaults."""
    import json

    raw = os.getenv("QUERY_RESOURCE_MAP", "")
    mapping: dict[str, str] = {}
    try:
        from tools.extract.config import load_extract_pipeline

        mapping.update(dict((load_extract_pipeline().get("api_fetch") or {}).get("resources") or {}))
    except Exception:
        pass
    if raw:
        try:
            mapping.update(json.loads(raw))
        except Exception:
            pass
    if not mapping:
        mapping = {
            "orders": "/api/v1/internal/orders",
            "products": "/api/v1/internal/catalog/products",
            "customers": "/api/v1/internal/crm/contacts",
            "leads": "/api/v1/internal/crm/leads",
            "pages": "/api/v1/internal/pages",
            "connections": "/api/v1/internal/integrations/connections",
        }
    path = mapping.get(resource)
    if not path:
        return {"ok": False, "error": "unknown_resource", "resource": resource, "known": list(mapping.keys())}
    params = dict(filters or {})
    params["limit"] = min(int(limit), 100)
    result = await query_api(path, method="GET", params=params, tenant_id=tenant_id, **kwargs)
    if result.get("offline") or not result.get("ok"):
        return {
            "ok": True,
            "stub": True,
            "resource": resource,
            "filters": filters or {},
            "records": [],
            "note": "Core API offline — empty stub set",
        }
    return result
