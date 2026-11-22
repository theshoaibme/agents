"""Shared HTTP helper for MFS sandbox adapters — host allowlist only."""

from __future__ import annotations

import os
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

_ALLOWED_HOST_SUFFIXES = (
    "bkash.com",
    "pay.bka.sh",
    "nagad.com.bd",
    "dutchbanglabank.com",
    "rocket.com.bd",
    "localhost",
    "127.0.0.1",
)


def _host_allowed(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    return any(host == s or host.endswith("." + s) for s in _ALLOWED_HOST_SUFFIXES)


async def mfs_get(url: str, headers: Optional[dict] = None, params: Optional[dict] = None) -> dict[str, Any]:
    if not _host_allowed(url):
        return {"ok": False, "error": "host_not_allowlisted", "url": url}
    timeout = float(os.getenv("MFS_HTTP_TIMEOUT", "15"))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers or {}, params=params or {})
            return {"ok": resp.status_code < 400, "status": resp.status_code, "data": _safe_json(resp)}
    except Exception as e:
        return {"ok": False, "error": str(e), "offline": True}


async def mfs_post(url: str, body: dict, headers: Optional[dict] = None) -> dict[str, Any]:
    if not _host_allowed(url):
        return {"ok": False, "error": "host_not_allowlisted", "url": url}
    timeout = float(os.getenv("MFS_HTTP_TIMEOUT", "15"))
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=body, headers=headers or {})
            return {"ok": resp.status_code < 400, "status": resp.status_code, "data": _safe_json(resp)}
    except Exception as e:
        return {"ok": False, "error": str(e), "offline": True}


def _safe_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception:
        return {"text": resp.text[:500]}
