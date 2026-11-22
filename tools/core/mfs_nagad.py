from __future__ import annotations

import os
from typing import Any

from tools.core.mfs_http import mfs_post


async def verify_sandbox(trx_id: str, expected_amount: float | None, **kwargs: Any) -> dict:
    base = (os.getenv("NAGAD_API_BASE") or "").rstrip("/")
    mid = os.getenv("NAGAD_MERCHANT_ID", "")
    if not base or not mid:
        return {"ok": False, "provider": "nagad", "error": "nagad_sandbox_env_unset", "mode": "sandbox"}
    path = kwargs.get("sandbox_path") or "/api/dfs/verify/payment"
    url = f"{base}{path}"
    body = {"merchantId": mid, "paymentRefId": trx_id, "amount": expected_amount}
    live = await mfs_post(url, body)
    if not live.get("ok"):
        return {"ok": False, "provider": "nagad", "mode": "sandbox", **live}
    data = live.get("data") or {}
    amount = float(data.get("amount") or expected_amount or 0)
    matched = expected_amount is None or abs(amount - float(expected_amount)) < 0.01
    return {
        "ok": True,
        "provider": "nagad",
        "mode": "sandbox",
        "trx_id": trx_id,
        "amount_bdt": amount,
        "matched": matched,
        "status": "settled" if matched else "amount_mismatch",
        "raw_ref": data.get("issuerPaymentRefNo") or trx_id,
    }
