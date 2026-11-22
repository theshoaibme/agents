from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent


def _read(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = deepcopy(base)
    for k, v in overlay.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _deep_merge(out[k], v)
        elif k in out and isinstance(out[k], list) and isinstance(v, list):
            # union preserving order
            seen = set()
            merged = []
            for item in out[k] + v:
                key = jsonable(item)
                if key not in seen:
                    seen.add(key)
                    merged.append(item)
            out[k] = merged
        else:
            out[k] = deepcopy(v)
    return out


def jsonable(x: Any) -> Any:
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    return str(x)


def list_profiles() -> list[str]:
    return sorted(p.stem for p in (ROOT / "profiles").glob("*.yaml"))


def load_profile(profile_id: str, overlay: str | None = None) -> dict[str, Any]:
    """Reusable base template + optional full custom overlay."""
    base_path = ROOT / "profiles" / f"{profile_id}.yaml"
    if not base_path.exists():
        raise FileNotFoundError(f"Unknown profile template: {profile_id}")
    data = _read(base_path)
    if overlay:
        over_path = ROOT / "overlays" / f"{overlay}.yaml"
        if not over_path.exists():
            # allow absolute / relative path
            over_path = Path(overlay)
        data = _deep_merge(data, _read(over_path))
    return data
