from __future__ import annotations

from typing import Any, Optional
from uuid import uuid4

from tools.ext._http import core_get, core_post


async def get_customer_crm(phone_or_email: str, tenant_id: Optional[str] = None, **kwargs: Any) -> dict:
    t = tenant_id or kwargs.get("tenant_id") or "default"
    live = await core_get(
        "/api/v1/internal/crm/contacts/lookup",
        headers={"X-Tenant-ID": t},
        params={"q": phone_or_email},
    )
    if live.get("ok"):
        return live
    return {
        "ok": True,
        "stub": True,
        "contact": {"id": "c_stub", "query": phone_or_email, "name": "Unknown", "orders_count": 0},
    }


async def create_lead_entry(
    name: str,
    phone: Optional[str] = None,
    notes: Optional[str] = None,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "create_lead_entry",
            "payload": {"name": name, "phone": phone, "notes": notes},
        }
    t = tenant_id or kwargs.get("tenant_id") or "default"
    body = {"name": name, "phone": phone, "notes": notes, **(kwargs.get("extra") or {})}
    live = await core_post("/api/v1/internal/crm/leads", body, headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "lead_id": f"lead_{uuid4().hex[:8]}", **body}


async def book_appointment(
    datetime_iso: str,
    contact_id: Optional[str] = None,
    confirmed: bool = False,
    tenant_id: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "book_appointment",
            "datetime_iso": datetime_iso,
            "contact_id": contact_id,
        }
    t = tenant_id or kwargs.get("tenant_id") or "default"
    body = {"datetime_iso": datetime_iso, "contact_id": contact_id, "title": kwargs.get("title", "Appointment")}
    live = await core_post("/api/v1/internal/crm/appointments", body, headers={"X-Tenant-ID": t})
    if live.get("ok"):
        return live
    return {"ok": True, "stub": True, "appointment_id": f"appt_{uuid4().hex[:8]}", **body}
