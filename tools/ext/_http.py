from __future__ import annotations

import os
from typing import Any, Optional

import httpx
from config import settings


def core_base() -> str:
    return os.getenv("CORE_API_URL") or settings.CORE_API_URL or "http://localhost:8000"


def timeout() -> float:
    return float(os.getenv("TOOL_HTTP_TIMEOUT", "15"))


async def core_get(path: str, headers: Optional[dict] = None, params: Optional[dict] = None) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=timeout()) as client:
            resp = await client.get(f"{core_base()}{path}", headers=headers or {}, params=params)
            if resp.status_code == 200:
                return {"ok": True, "status": resp.status_code, "data": resp.json()}
            return {"ok": False, "status": resp.status_code, "error": resp.text[:500]}
    except Exception as e:
        return {"ok": False, "error": str(e), "offline": True}


async def core_post(path: str, body: dict, headers: Optional[dict] = None) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=timeout()) as client:
            resp = await client.post(f"{core_base()}{path}", json=body, headers=headers or {})
            parsed: Any = None
            try:
                parsed = resp.json()
            except Exception:
                parsed = None
            if resp.status_code in (200, 201):
                return {"ok": True, "status": resp.status_code, "data": parsed if parsed is not None else {}}
            out: dict[str, Any] = {
                "ok": False,
                "status": resp.status_code,
                "error": (resp.text or "")[:500],
            }
            if isinstance(parsed, dict):
                out["data"] = parsed
            return out
    except Exception as e:
        return {"ok": False, "error": str(e), "offline": True}
