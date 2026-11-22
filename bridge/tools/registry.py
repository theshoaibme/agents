from __future__ import annotations

import importlib
from typing import Any, Callable

from bridge.config_loader import BridgeConfig


def load_tool_fns(cfg: BridgeConfig) -> dict[str, Callable]:
    out: dict[str, Callable] = {}
    for name, meta in (cfg.tools.get("tools") or {}).items():
        module_name = meta["module"]
        fn_name = meta["function"]
        mod = importlib.import_module(module_name)
        out[name] = getattr(mod, fn_name)
    return out


def tool_meta(cfg: BridgeConfig, name: str) -> dict[str, Any]:
    return (cfg.tools.get("tools") or {}).get(name, {})
