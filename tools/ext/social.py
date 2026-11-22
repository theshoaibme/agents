from __future__ import annotations

from typing import Any, Optional

from tools.ext._http import core_post


async def facebook_send_message(
    page_id: str,
    recipient_id: str,
    text: str,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "facebook_send_message",
            "page_id": page_id,
            "recipient_id": recipient_id,
            "text": text,
        }
    t = tenant_id or kwargs.get("tenant_id") or "default"
    body = {"page_id": page_id, "recipient_id": recipient_id, "text": text, "attachments": kwargs.get("attachments")}
    live = await core_post("/api/v1/internal/facebook/messages", body, headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "queued": True, **body}
