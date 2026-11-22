"""Fire-and-forget agent-seen callback to Core."""

from __future__ import annotations

import logging
import os
from typing import Optional, Sequence

import httpx

logger = logging.getLogger(__name__)


def _base() -> str:
    return (os.getenv("CORE_API_URL") or "http://127.0.0.1:8003").rstrip("/")


def _token() -> str:
    return (
        os.getenv("INTERNAL_API_TOKEN")
        or os.getenv("BMS_INTERNAL_TOKEN")
        or os.getenv("INTERNAL_SERVICE_TOKEN")
        or ""
    )


async def emit_seen(
    session_id: str,
    message_ids: Sequence[str],
    tenant_id: Optional[str] = None,
) -> None:
    ids = [str(i) for i in message_ids if str(i).strip()]
    if not session_id or not ids:
        return
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    tok = _token()
    if tok:
        headers["X-Internal-Token"] = tok
        headers["Authorization"] = f"Bearer {tok}"
    if tenant_id:
        headers["X-Tenant-ID"] = str(tenant_id)
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            await client.post(
                f"{_base()}/api/internal/v1/portal/chat/seen",
                json={"session_id": session_id, "message_ids": ids},
                headers=headers,
            )
    except Exception as exc:
        logger.warning("seen callback failed: %s", exc)
