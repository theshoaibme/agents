"""Load Bangladesh district catalog from config/bd_districts.yaml."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def load_bd_districts() -> dict[str, Any]:
    path = ROOT / "config" / "bd_districts.yaml"
    if not path.exists():
        return {"districts": [], "fees": {"inside_dhaka_bdt": 60, "outside_dhaka_bdt": 120}}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def clear_bd_geo_cache() -> None:
    load_bd_districts.cache_clear()


def match_district(text: str) -> Optional[dict[str, Any]]:
    """Match Latin aliases or Bengali script names; longest alias wins."""
    raw = text or ""
    low = raw.lower()
    best: Optional[dict[str, Any]] = None
    best_len = 0
    for d in load_bd_districts().get("districts") or []:
        candidates = [str(a) for a in (d.get("aliases") or [])]
        bn = d.get("bn")
        if bn:
            candidates.append(str(bn))
        candidates.append(str(d.get("name") or ""))
        for c in candidates:
            if not c:
                continue
            # Bengali: case-sensitive substring; Latin: lower
            if re.search(r"[\u0980-\u09FF]", c):
                hit = c in raw
                length = len(c)
            else:
                hit = c.lower() in low
                length = len(c)
            if hit and length >= best_len:
                best = d
                best_len = length
    return best


def phone_from_text(text: str) -> Optional[str]:
    cfg = load_bd_districts()
    pattern = cfg.get("phone_regex") or r"(?:\+?88)?01[3-9]\d{8}"
    m = re.search(pattern, text or "")
    return m.group(0) if m else None


def fee_for(district: Optional[dict[str, Any]]) -> float:
    fees = load_bd_districts().get("fees") or {}
    if district and district.get("delivery_fee_bdt") is not None:
        return float(district["delivery_fee_bdt"])
    if district and district.get("inside_dhaka"):
        return float(fees.get("inside_dhaka_bdt", 60))
    return float(fees.get("outside_dhaka_bdt", 120))
