from __future__ import annotations

from typing import Any

from tools.ext._http import core_get

# Mirrors ClientServicesManager catalog keys (read-only overview for Finals agent)
_SYSTEM_SERVICES = [
    {"key": "chat_support", "name": "Chat support", "category": "engagement"},
    {"key": "ai_agents", "name": "AI Agents", "category": "ai"},
    {"key": "unified_inbox", "name": "Unified inbox", "category": "inbox"},
    {"key": "catalog", "name": "Catalog", "category": "commerce"},
    {"key": "inventory", "name": "Inventory", "category": "inventory"},
    {"key": "crm", "name": "CRM & Sales", "category": "ops"},
    {"key": "billing_credits", "name": "Billing & credits", "category": "finance"},
    {"key": "voice_agents", "name": "Voice agents", "category": "ai"},
    {"key": "reporting", "name": "Reporting", "category": "ops"},
]


async def list_system_services(**kwargs: Any) -> dict:
    live = await core_get("/portal/api/billing/plans")
    return {
        "ok": True,
        "services": _SYSTEM_SERVICES,
        "count": len(_SYSTEM_SERVICES),
        "plans_hint": live.get("data") if isinstance(live, dict) else None,
        "stub_services": True,
    }


async def get_finals_overview(tenant_id: str | None = None, **kwargs: Any) -> dict:
    finance = await core_get("/portal/api/finance") if False else {}  # optional; may 404
    return {
        "ok": True,
        "tenant_id": tenant_id or "default",
        "services_total": len(_SYSTEM_SERVICES),
        "services_enabled_estimate": len(_SYSTEM_SERVICES),
        "sponsors": {"note": "Use portal sponsors API when available", "stub": True},
        "finance": finance or {"stub": True, "note": "Portal FinancePanel / PortalFinanceService"},
        "categories": sorted({s["category"] for s in _SYSTEM_SERVICES}),
    }
