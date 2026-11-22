from __future__ import annotations

from typing import Any, Optional


async def calculate_reorder_level(
    current_stock: Optional[int] = None,
    daily_burn_rate: Optional[float] = None,
    lead_time_days: int = 5,
    safety_stock_days: int = 3,
    **kwargs: Any,
) -> dict:
    stock = int(current_stock if current_stock is not None else kwargs.get("stock", 0))
    burn = float(
        daily_burn_rate
        or kwargs.get("burn_rate")
        or kwargs.get("daily_sales")
        or kwargs.get("velocity")
        or 1.0
    )
    lead = int(lead_time_days or kwargs.get("lead_time", 5))
    safety = int(burn * safety_stock_days)
    reorder_point = int((lead * burn) + safety)
    needs = stock <= reorder_point
    return {
        "current_stock": stock,
        "daily_burn_rate": burn,
        "lead_time_days": lead,
        "reorder_point": reorder_point,
        "needs_reorder": needs,
        "recommended_order_quantity": int(burn * 30) if needs else 0,
    }
