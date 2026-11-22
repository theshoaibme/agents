from __future__ import annotations

from typing import Any, Optional


async def track_consignment(
    tracking_code: Optional[str] = None,
    courier: str = "steadfast",
    **kwargs: Any,
) -> dict:
    code = tracking_code or kwargs.get("tracking_id") or kwargs.get("code") or "TRK-00000"
    return {
        "tracking_code": code,
        "courier": courier.lower(),
        "current_status": "in_transit",
        "last_hub": "Tejgaon Hub, Dhaka",
        "estimated_delivery": "Within 24 hours",
        "delivery_man_contact": "01700000000",
    }
