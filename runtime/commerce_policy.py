"""Load bargaining + follow-up policy from YAML; merge client execution_limits overrides."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def load_commerce_automations() -> dict[str, Any]:
    path = ROOT / "config" / "commerce_automations.yaml"
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def clear_commerce_cache() -> None:
    load_commerce_automations.cache_clear()


def followup_policy(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict((load_commerce_automations().get("product_inquiry_followup") or {}))
    o = overrides or {}
    window = o.get("followup_window") or base.get("default_window") or "2h"
    windows = base.get("windows") or {}
    win = windows.get(window) or windows.get(base.get("default_window")) or {"seconds": 7200}
    templates = dict(base.get("templates") or {})
    if o.get("followup_message"):
        templates["custom"] = str(o["followup_message"])
    return {
        "enabled": bool(o.get("followup_enabled", base.get("enabled_default", False))),
        "window": window,
        "delay_seconds": int(win.get("seconds", 7200)),
        "channel": base.get("channel", "conversation_origin"),
        "allowed_channels": list(base.get("allowed_channels") or []),
        "cancel_on": list(base.get("cancel_on") or []),
        "respect_quiet_hours": bool(base.get("respect_quiet_hours", True)),
        "max_reminders_per_inquiry": int(base.get("max_reminders_per_inquiry", 1)),
        "templates": templates,
        "primary_agent": base.get("primary_agent", "sales"),
    }


def bargaining_policy(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    base = dict((load_commerce_automations().get("bargaining") or {}))
    o = overrides or {}
    enabled = bool(o.get("bargaining_enabled", base.get("enabled_default", False)))
    min_price = o.get("bargaining_min_price", base.get("min_price"))
    try:
        min_price = float(min_price) if min_price is not None and min_price != "" else None
    except (TypeError, ValueError):
        min_price = None
    ratio = float(o.get("bargaining_min_price_ratio", base.get("min_price_ratio", 0.9)))
    return {
        "enabled": enabled,
        "strict_fixed_price": not enabled,
        "min_price": min_price,
        "min_price_ratio": ratio,
        "order_confirmation": dict(base.get("order_confirmation") or {}),
        "injection_and_bargain_detect": dict(base.get("injection_and_bargain_detect") or {}),
    }


def floor_price(list_price: float, policy: dict[str, Any]) -> float:
    """Lowest price the agent may reveal given bargaining policy."""
    if policy.get("strict_fixed_price") or not policy.get("enabled"):
        return float(list_price)
    ratio_floor = float(list_price) * float(policy.get("min_price_ratio") or 0.9)
    abs_floor = policy.get("min_price")
    if abs_floor is None:
        return max(ratio_floor, 0.0)
    return max(ratio_floor, float(abs_floor), 0.0)


def detect_injection_or_force_bargain(text: str, policy: dict[str, Any] | None = None) -> dict[str, Any]:
    pol = policy or bargaining_policy()
    detect = pol.get("injection_and_bargain_detect") or {}
    patterns = [str(p).lower() for p in (detect.get("flag_patterns") or [])]
    low = (text or "").lower()
    hits = [p for p in patterns if p in low]
    return {
        "flagged": bool(hits),
        "hits": hits,
        "action": detect.get("on_detect", "refuse_bargain_keep_list_price") if hits else None,
    }
