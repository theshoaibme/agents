from __future__ import annotations

from typing import Any


async def calculate_courier_charge(district: str, weight_kg: float = 1.0, **kwargs: Any) -> dict:
    d = (district or "").lower()
    base = 60.0 if d in ("dhaka", "gazipur", "narayanganj") else 120.0
    extra = max(0.0, float(weight_kg) - 1.0) * 20.0
    return {
        "ok": True,
        "district": district,
        "weight_kg": weight_kg,
        "charge_bdt": round(base + extra, 2),
        "eta_days": 1 if base == 60 else 2,
    }


async def calculate_shipping_rates(district: str, weight_kg: float = 1.0, **kwargs: Any) -> dict:
    single = await calculate_courier_charge(district, weight_kg, **kwargs)
    return {
        "ok": True,
        "options": [
            {**single, "courier": "steadfast"},
            {**single, "courier": "pathao", "charge_bdt": round(single["charge_bdt"] * 1.05, 2)},
        ],
    }
