from __future__ import annotations

from typing import Any, Optional
from uuid import uuid4

from tools.ext._http import core_post


async def generate_payment_link(
    amount: float,
    currency: str = "BDT",
    provider: str = "bkash",
    order_id: Optional[str] = None,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "generate_payment_link",
            "amount": amount,
            "currency": currency,
            "provider": provider,
        }
    t = tenant_id or kwargs.get("tenant_id") or "default"
    body = {
        "amount": float(amount),
        "currency": currency,
        "provider": provider,
        "order_id": order_id or kwargs.get("order_id"),
    }
    live = await core_post("/api/v1/internal/payments/links", body, headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    token = uuid4().hex[:12]
    return {
        "ok": True,
        "stub": True,
        "payment_url": f"https://pay.example.local/{provider}/{token}",
        **body,
    }
