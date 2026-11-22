"""Local CallSim driver tools — HTTP to Rust agent telephony sim (MCP-friendly)."""
from __future__ import annotations

import os
from typing import Any, Optional

import httpx

from tools.ext._http import core_post


def _agent_base() -> str:
    return os.getenv("AGENT_URL", os.getenv("BMS_AGENT_URL", "http://127.0.0.1:8001")).rstrip("/")


async def _agent_post(path: str, body: dict) -> dict:
    url = f"{_agent_base()}{path}"
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(url, json=body)
            data = r.json() if r.content else {}
            if r.status_code >= 400:
                return {"ok": False, "status": r.status_code, "error": data}
            return {"ok": True, **(data if isinstance(data, dict) else {"data": data})}
    except Exception as e:
        return {"ok": False, "error": str(e), "hint": "Start Rust agent on :8001"}


async def call_sim_start(
    merchant_name: str = "BMS Merchant",
    customer_phone: str = "+8801712345678",
    profile_id: str = "cod_confirm",
    persona_mode: str = "friendly",
    prefetch: Optional[dict] = None,
    sim_bypass_window: bool = True,
    language: str = "bn",
    **kwargs: Any,
) -> dict:
    """Start dual-side text CallSim with optional prefetched order/CRM facts."""
    body = {
        "merchant_name": merchant_name,
        "customer_phone": customer_phone,
        "profile_id": profile_id,
        "persona_mode": persona_mode,
        "prefetch": prefetch or kwargs.get("order_context") or {},
        "sim_bypass_window": sim_bypass_window,
        "language": language,
        "direction": kwargs.get("direction") or "sim",
    }
    return await _agent_post("/api/telephony/v1/sim/start", body)


async def call_sim_utter(
    sim_id: str,
    text: str,
    seat: str = "b",
    offline_edge: bool = True,
    **kwargs: Any,
) -> dict:
    body = {
        "text": text,
        "seat": seat,
        "offline_edge": offline_edge,
        "edge_reply": kwargs.get("edge_reply"),
    }
    return await _agent_post(f"/api/telephony/v1/sim/{sim_id}/utter", body)


async def call_sim_hangup(
    sim_id: str,
    disposition: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    body = {"disposition": disposition}
    return await _agent_post(f"/api/telephony/v1/sim/{sim_id}/hangup", body)


async def prefetch_call_context(
    order_id: Optional[str] = None,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    """
    Prefetch order/CRM into a CallContext-shaped dict (once at call start).
    Tries Core MCP/internal; falls back to demo fixture for local sandbox.
    """
    t = tenant_id or kwargs.get("tenant_id") or "default"
    if order_id:
        live = await core_post(
            "/api/v1/internal/orders/lookup",
            {"order_id": order_id},
            headers={"X-Tenant-ID": t},
        )
        if live.get("ok") and isinstance(live.get("data"), dict):
            d = live["data"]
            return {
                "ok": True,
                "source": "core",
                "prefetch": {
                    "order_id": d.get("order_id") or order_id,
                    "customer_name": d.get("customer_name") or d.get("name") or "Customer",
                    "amount": float(d.get("amount") or d.get("total") or 0),
                    "currency": d.get("currency") or "Taka",
                    "address": d.get("address") or d.get("shipping_address") or "",
                    "delivery_fee": float(d.get("delivery_fee") or 70),
                    "items_summary": d.get("items_summary") or d.get("items") or "",
                    "language": kwargs.get("language") or "bn",
                },
            }
    return {
        "ok": True,
        "source": "demo_fixture",
        "prefetch": {
            "order_id": order_id or "ORD-1001",
            "customer_name": kwargs.get("customer_name") or "Shoaib",
            "amount": float(kwargs.get("amount") or 2450),
            "currency": "Taka",
            "address": kwargs.get("address") or "Mirpur, Dhaka",
            "delivery_fee": float(kwargs.get("delivery_fee") or 70),
            "items_summary": kwargs.get("items_summary") or "1x Black Leather Jacket",
            "language": kwargs.get("language") or "bn",
        },
    }
