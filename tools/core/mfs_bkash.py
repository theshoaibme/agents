from __future__ import annotations

import os
from typing import Any

from tools.core.mfs_http import mfs_get


async def verify_sandbox(trx_id: str, expected_amount: float | None, **kwargs: Any) -> dict:
    base = (os.getenv("BKASH_API_BASE") or "").rstrip("/")
    key = os.getenv("BKASH_APP_KEY", "")
    if not base or not key:
        return {"ok": False, "provider": "bkash", "error": "bkash_sandbox_env_unset", "mode": "sandbox"}
    path = kwargs.get("sandbox_path") or "/v1.2.0-beta/tokenized/payment/search/trx"
    url = f"{base}{path}/{trx_id}"
    headers = {"Authorization": f"Bearer {os.getenv('BKASH_APP_SECRET', '')}", "X-App-Key": key}
    live = await mfs_get(url, headers=headers)
    if not live.get("ok"):
        return {"ok": False, "provider": "bkash", "mode": "sandbox", **live}
    data = live.get("data") or {}
    amount = float(data.get("amount") or data.get("transactionAmount") or expected_amount or 0)
    matched = expected_amount is None or abs(amount - float(expected_amount)) < 0.01
    return {
        "ok": True,
        "provider": "bkash",
        "mode": "sandbox",
        "trx_id": trx_id,
        "amount_bdt": amount,
        "matched": matched,
        "status": "settled" if matched else "amount_mismatch",
        "raw_ref": data.get("trxID") or data.get("paymentID"),
    }
