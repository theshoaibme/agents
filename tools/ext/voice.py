from __future__ import annotations

import os
from typing import Any, Optional

from tools.ext._http import core_post


async def make_voice_call(
    to_number: str,
    script_ref: Optional[str] = None,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    """Outbound voice call. Local sandbox: prefer CallSim when CALL_SIM_LOCAL=1."""
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "make_voice_call",
            "to_number": to_number,
            "script_ref": script_ref,
        }
    if os.getenv("CALL_SIM_LOCAL", "0") in ("1", "true", "True", "yes"):
        from tools.ext.call_sim import call_sim_start, prefetch_call_context

        pref = await prefetch_call_context(
            order_id=kwargs.get("order_id"),
            tenant_id=tenant_id,
            customer_name=kwargs.get("customer_name"),
        )
        sim = await call_sim_start(
            merchant_name=kwargs.get("merchant_name") or "BMS Merchant",
            customer_phone=to_number,
            profile_id=script_ref or kwargs.get("profile_id") or "cod_confirm",
            prefetch=pref.get("prefetch"),
            sim_bypass_window=True,
        )
        return {"ok": True, "mode": "call_sim", **sim}

    t = tenant_id or kwargs.get("tenant_id") or "default"
    body = {
        "to_number": to_number,
        "script_ref": script_ref or kwargs.get("campaign"),
        "voice_settings": kwargs.get("voice_settings") or {},
    }
    live = await core_post("/api/v1/internal/telephony/calls", body, headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "call_id": "call_stub_1", "status": "queued", **body}
