"""Orchestrate extract stages from config/extract_pipeline.yaml — order is authoritative."""

from __future__ import annotations

import importlib
import logging
from typing import Any

from tools.extract.config import load_extract_pipeline

logger = logging.getLogger(__name__)


async def run_extract_pipeline(**kwargs: Any) -> dict[str, Any]:
    cfg = load_extract_pipeline()
    stages = list(cfg.get("stages") or [])
    attempts: list[dict[str, Any]] = []

    for stage in stages:
        if not stage.get("enabled", True):
            continue
        sid = stage.get("id", "?")
        module_name = stage.get("module")
        fn_name = stage.get("function", "try_extract")
        if not module_name:
            continue
        try:
            mod = importlib.import_module(module_name)
            fn = getattr(mod, fn_name)
            result = await fn(**kwargs)
        except Exception as exc:
            logger.warning("extract stage %s failed: %s", sid, exc)
            attempts.append({"stage": sid, "ok": False, "error": str(exc)})
            continue

        attempts.append(
            {
                "stage": sid,
                "ok": bool(result.get("ok")),
                "is_fallback": bool(stage.get("is_fallback")),
                "error": result.get("error"),
            }
        )
        if result.get("ok"):
            result["pipeline"] = {
                "winner": sid,
                "is_fallback": bool(stage.get("is_fallback")),
                "attempts": attempts,
            }
            # Central memory note (optional, non-fatal)
            try:
                from bridge.memory import get_agent_memory

                get_agent_memory().remember(f"extract:{sid}:{kwargs.get('resource') or kwargs.get('query_name') or kwargs.get('path')}")
            except Exception:
                pass
            return result

    return {
        "ok": False,
        "error": "extract_pipeline_exhausted",
        "pipeline": {"winner": None, "attempts": attempts},
        "hint": "Fast path is db_readonly then api_fetch; MCP is last fallback.",
    }


async def extract_data(**kwargs: Any) -> dict[str, Any]:
    """Tool entrypoint — always runs YAML stage order (DB/API before MCP)."""
    return await run_extract_pipeline(**kwargs)
