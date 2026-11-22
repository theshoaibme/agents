from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def load_extract_pipeline() -> dict[str, Any]:
    path = ROOT / "config" / "extract_pipeline.yaml"
    if not path.exists():
        return {"stages": []}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {"stages": []}


def clear_extract_cache() -> None:
    load_extract_pipeline.cache_clear()
