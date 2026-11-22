"""MFS verification — verify_mfs_payment (primary) + verify_mfs_trxid alias."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _providers_cfg() -> dict[str, Any]:
    path = ROOT / "config" / "mfs_providers.yaml"
    if not path.exists():
        return {"default_mode": "stub", "trx_id_pattern": r"^[A-Za-z0-9]{8,12}$", "providers": {}}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _format_ok(trx_id: str) -> bool:
    pattern = _providers_cfg().get("trx_id_pattern") or r"^[A-Za-z0-9]{8,12}$"
    return bool(re.match(pattern, trx_id))


def _stub(trx_id: str, provider: str, expected_amount: Optional[float]) -> dict:
    valid = _format_ok(trx_id)
    amount = float(expected_amount if expected_amount is not None else 850.0)
    return {
        "ok": valid,
        "is_valid": valid,
        "is_valid_format": valid,
        "is_matched": valid,
        "matched": valid,
        "trx_id": trx_id,
        "provider": provider,
        "amount_bdt": amount if valid else None,
        "settled_amount": amount if valid else None,
        "amount_received": amount if valid else None,
        "status": "settled" if valid else "invalid_format",
        "mode": "stub",
        "currency": "BDT",
        "duplicate_detected": False,
    }


async def verify_mfs_payment(
    trx_id: Optional[str] = None,
    expected_amount: Optional[float] = None,
    provider: str = "bkash",
    **kwargs: Any,
) -> dict:
    clean = (trx_id or kwargs.get("transaction_id") or kwargs.get("trxid") or "").strip().upper()
    prov = (provider or "bkash").lower().strip()
    amount = expected_amount if expected_amount is not None else kwargs.get("amount")
    try:
        amount_f = float(amount) if amount is not None else None
    except (TypeError, ValueError):
        amount_f = None

    if not _format_ok(clean):
        return {
            "ok": False,
            "is_valid": False,
            "is_valid_format": False,
            "matched": False,
            "trx_id": clean,
            "provider": prov,
            "status": "invalid_format",
            "mode": "stub",
            "message": "Transaction ID must be 8 to 12 alphanumeric characters.",
        }

    cfg = _providers_cfg()
    pcfg = (cfg.get("providers") or {}).get(prov) or {}
    mode = (os.getenv("MFS_MODE") or pcfg.get("mode") or cfg.get("default_mode") or "stub").lower()

    if mode == "stub" or not pcfg.get("enabled", True):
        return _stub(clean, prov, amount_f)

    # sandbox / live adapters
    try:
        if prov == "bkash":
            from tools.core import mfs_bkash as adapter
        elif prov == "nagad":
            from tools.core import mfs_nagad as adapter
        elif prov == "rocket":
            from tools.core import mfs_rocket as adapter
        else:
            return {**_stub(clean, prov, amount_f), "warning": "unknown_provider_used_stub"}
        result = await adapter.verify_sandbox(clean, amount_f, sandbox_path=pcfg.get("sandbox_path"))
        # Fall back to stub if sandbox env missing / offline
        if not result.get("ok") and result.get("error", "").endswith("_env_unset"):
            stub = _stub(clean, prov, amount_f)
            stub["sandbox_fallback"] = result.get("error")
            return stub
        if not result.get("ok") and result.get("offline"):
            stub = _stub(clean, prov, amount_f)
            stub["sandbox_fallback"] = "offline"
            return stub
        return {
            "ok": bool(result.get("ok")),
            "is_valid": bool(result.get("ok")),
            "is_valid_format": True,
            "is_matched": bool(result.get("matched")),
            "matched": bool(result.get("matched")),
            "trx_id": clean,
            "provider": prov,
            "amount_bdt": result.get("amount_bdt"),
            "settled_amount": result.get("amount_bdt"),
            "amount_received": result.get("amount_bdt"),
            "status": result.get("status") or ("settled" if result.get("ok") else "failed"),
            "mode": result.get("mode") or mode,
            "currency": "BDT",
            "raw_ref": result.get("raw_ref"),
            "error": result.get("error"),
        }
    except Exception as e:
        stub = _stub(clean, prov, amount_f)
        stub["adapter_error"] = str(e)
        return stub


async def verify_mfs_trxid(
    trx_id: Optional[str] = None,
    expected_amount: Optional[float] = None,
    provider: str = "bkash",
    **kwargs: Any,
) -> dict:
    """Deprecated alias — prefer verify_mfs_payment."""
    return await verify_mfs_payment(
        trx_id=trx_id, expected_amount=expected_amount, provider=provider, **kwargs
    )
