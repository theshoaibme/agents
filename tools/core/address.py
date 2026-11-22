from __future__ import annotations

from typing import Any, Optional

from tools.core.bd_geo import fee_for, match_district, phone_from_text


async def parse_bangladesh_address(
    raw_address: Optional[str] = None,
    address: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    input_address = raw_address or address or kwargs.get("text") or kwargs.get("delivery_address") or ""
    matched = match_district(input_address)
    if matched:
        detected = str(matched.get("name") or "Unknown")
        inside = bool(matched.get("inside_dhaka"))
    else:
        detected = "Unknown"
        inside = False
    phone = phone_from_text(input_address)
    return {
        "raw_input": input_address,
        "detected_district": detected,
        "contact_phone": phone,
        "standardized_address": input_address.strip(),
        "is_inside_dhaka": inside,
        "estimated_delivery_fee": fee_for(matched),
        "matched": bool(matched),
    }
