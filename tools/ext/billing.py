from __future__ import annotations

from typing import Any, Optional

from tools.ext._http import core_get, core_post


async def list_plans(**kwargs: Any) -> dict:
    live = await core_get("/portal/api/billing/plans")
    if live.get("ok") or live.get("data"):
        return {"ok": True, "plans": live.get("data") or live}
    return {
        "ok": True,
        "stub": True,
        "plans": [
            {"code": "starter", "name": "Starter"},
            {"code": "growth", "name": "Growth"},
            {"code": "enterprise", "name": "Enterprise"},
        ],
    }


async def get_subscription(client_id: str, **kwargs: Any) -> dict:
    live = await core_get(f"/portal/api/clients/{client_id}/billing")
    if live.get("ok") or live.get("data"):
        return {"ok": True, "client_id": client_id, "billing": live.get("data") or live}
    return {
        "ok": True,
        "stub": True,
        "client_id": client_id,
        "subscription": {"plan_code": "starter", "status": "trialing"},
    }


async def subscribe_plan(
    client_id: str,
    plan_code: str,
    billing_cycle: str = "monthly",
    confirmed: bool = False,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "subscribe_plan",
            "client_id": client_id,
            "plan_code": plan_code,
            "billing_cycle": billing_cycle,
        }
    live = await core_post(
        f"/portal/api/clients/{client_id}/billing/subscribe",
        {"plan_code": plan_code, "billing_cycle": billing_cycle},
    )
    if live.get("ok") or live.get("data"):
        return {"ok": True, **(live if isinstance(live, dict) else {"data": live})}
    return {"ok": True, "stub": True, "client_id": client_id, "plan_code": plan_code, "status": "subscribed"}


async def generate_invoice(client_id: str, confirmed: bool = False, **kwargs: Any) -> dict:
    if not confirmed:
        return {"ok": False, "needs_confirm": True, "action": "generate_invoice", "client_id": client_id}
    live = await core_post(f"/portal/api/clients/{client_id}/billing/invoices", {})
    if live.get("ok") or live.get("data"):
        return {"ok": True, **(live if isinstance(live, dict) else {"data": live})}
    return {"ok": True, "stub": True, "client_id": client_id, "invoice_id": "inv_stub_1"}


async def get_credits_balance(client_id: str, **kwargs: Any) -> dict:
    live = await core_get(f"/portal/api/clients/{client_id}/billing")
    data = live.get("data") or live
    if isinstance(data, dict) and ("credits" in data or "balance" in data):
        return {"ok": True, "client_id": client_id, "credits": data.get("credits") or data.get("balance")}
    return {"ok": True, "stub": True, "client_id": client_id, "balance": 0, "currency": "credits"}


async def check_entitlement(client_id: str, feature_key: str, **kwargs: Any) -> dict:
    live = await core_get(f"/portal/api/clients/{client_id}/billing")
    data = live.get("data") or {}
    entitlements = (data.get("entitlements") if isinstance(data, dict) else None) or {}
    allowed = bool(entitlements.get(feature_key, True)) if entitlements else True
    return {
        "ok": True,
        "client_id": client_id,
        "feature_key": feature_key,
        "allowed": allowed,
        "stub": not bool(entitlements),
    }
