from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class PathDecision:
    path: str  # fast | deep | reasoning
    model_ref: str
    model_id: str
    max_tokens: int
    temperature: float
    reason: str
    allowed_tools: list[str]


def _load_yaml(rel: str) -> dict:
    p = ROOT / rel
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def resolve_model_id(models_cfg: dict, ref: str) -> str:
    meta = (models_cfg.get("models") or {}).get(ref) or {}
    env_name = meta.get("id_env")
    if env_name and os.getenv(env_name):
        return os.getenv(env_name)  # type: ignore
    return str(meta.get("default_id") or os.getenv("MODEL_FAST_FREE") or "llama-3.1-8b-instant")


def choose_path(user_text: str, intent_tools: list[str] | None = None) -> PathDecision:
    """Select fast vs deep. Fast ALWAYS uses dedicated free/lightweight model_ref."""
    fast_cfg = _load_yaml("config/fast_path.yaml")
    models_cfg = _load_yaml("config/models.yaml")
    intent_tools = intent_tools or []

    if not fast_cfg.get("enabled", True):
        ref = fast_cfg.get("deep_model_ref", "default_standard")
        return PathDecision(
            "deep",
            ref,
            resolve_model_id(models_cfg, ref),
            int((fast_cfg.get("token_budget") or {}).get("deep_max_tokens", 2048)),
            float((fast_cfg.get("temperature") or {}).get("deep", 0.3)),
            "fast_path_disabled",
            [],
        )

    force_deep = set(fast_cfg.get("force_deep_if_tools") or [])
    if any(t in force_deep for t in intent_tools):
        ref = fast_cfg.get("deep_model_ref", "default_standard")
        return PathDecision(
            "deep",
            ref,
            resolve_model_id(models_cfg, ref),
            int((fast_cfg.get("token_budget") or {}).get("deep_max_tokens", 2048)),
            float((fast_cfg.get("temperature") or {}).get("deep", 0.3)),
            "forced_by_tool",
            [],
        )

    text = (user_text or "").strip()
    lower = text.lower()
    triggers = fast_cfg.get("fast_triggers") or {}
    for deny in triggers.get("deny_keyword_any") or []:
        if deny.lower() in lower:
            ref = fast_cfg.get("deep_model_ref", "default_standard")
            return PathDecision(
                "deep",
                ref,
                resolve_model_id(models_cfg, ref),
                int((fast_cfg.get("token_budget") or {}).get("deep_max_tokens", 2048)),
                float((fast_cfg.get("temperature") or {}).get("deep", 0.3)),
                f"deny_keyword:{deny}",
                [],
            )

    words = re.findall(r"\S+", text)
    short_enough = len(text) <= int(triggers.get("max_user_chars", 160)) and len(words) <= int(
        triggers.get("max_words", 28)
    )
    hit = any(k.lower() in lower for k in (triggers.get("keyword_any") or []))

    if short_enough and hit:
        ref = fast_cfg.get("fast_model_ref", "fast_free")
        deep_ref = fast_cfg.get("deep_model_ref", "default_standard")
        # Safety: never allow same resolved id as deep when envs misconfigured
        fast_id = resolve_model_id(models_cfg, ref)
        deep_id = resolve_model_id(models_cfg, deep_ref)
        if fast_id == deep_id:
            fast_id = os.getenv("MODEL_FAST_FREE_FALLBACK", "llama-3.1-8b-instant")
        return PathDecision(
            "fast",
            ref,
            fast_id,
            int((fast_cfg.get("token_budget") or {}).get("fast_max_tokens", 256)),
            float((fast_cfg.get("temperature") or {}).get("fast", 0.1)),
            "heuristic_fast",
            list(fast_cfg.get("fast_allowed_tools") or []),
        )

    ref = fast_cfg.get("deep_model_ref", "default_standard")
    return PathDecision(
        "deep",
        ref,
        resolve_model_id(models_cfg, ref),
        int((fast_cfg.get("token_budget") or {}).get("deep_max_tokens", 2048)),
        float((fast_cfg.get("temperature") or {}).get("deep", 0.3)),
        "default_deep",
        [],
    )
