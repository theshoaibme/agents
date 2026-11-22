from __future__ import annotations

from typing import Any


def draft_reply(ctx: dict[str, Any], topic: str = "", tone: str = "friendly") -> dict:
    business = (ctx.get("business_context") or {}).get("business_name", "our store")
    body = (
        f"Thank you for reaching out to {business}. "
        f"Regarding “{topic or 'your request'}”, we are looking into this and will update you shortly."
    )
    return {"ok": True, "tone": tone, "draft": body}
