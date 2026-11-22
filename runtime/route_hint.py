from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]

_SECTION_RE = re.compile(r"^##\s+(\w+)\s*$", re.MULTILINE)
_SUBSECTION_RE = re.compile(r"^###\s+(\w+)\s*$", re.MULTILINE)
_WEIGHT_DEFAULT_RE = re.compile(r"^weight_default:\s*([0-9.]+)\s*$", re.MULTILINE)


@dataclass
class RouteHintResult:
    route: str
    scores: dict[str, float]
    confidence: float
    method: str  # weighted_lexicon | llm_refine | default
    matched: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_routing_policy() -> dict:
    path = ROOT / "config" / "routing.yaml"
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _parse_phrase_line(line: str, default_weight: float) -> dict | None:
    raw = line.strip()
    if not raw.startswith("-"):
        return None
    body = raw[1:].strip()
    if not body or body.startswith("#"):
        return None
    if body.lower().startswith("require:"):
        return None
    weight = default_weight
    text = body
    if "|" in body:
        left, right = body.rsplit("|", 1)
        text = left.strip()
        try:
            weight = float(right.strip())
        except ValueError:
            text = body
            weight = default_weight
    if not text:
        return None
    return {"text": text, "weight": weight}


def _parse_combo_line(line: str) -> dict | None:
    raw = line.strip()
    if not raw.startswith("-"):
        return None
    body = raw[1:].strip()
    if not body.lower().startswith("require:"):
        return None
    parts = [p.strip() for p in body.split("|")]
    require: list[str] = []
    also: list[str] = []
    weight = 4.0
    for part in parts:
        low = part.lower()
        if low.startswith("require:"):
            require = [x.strip() for x in part.split(":", 1)[1].split(",") if x.strip()]
        elif low.startswith("also:"):
            also = [x.strip() for x in part.split(":", 1)[1].split(",") if x.strip()]
        elif low.startswith("weight:"):
            try:
                weight = float(part.split(":", 1)[1].strip())
            except ValueError:
                pass
    if not require or not also:
        return None
    return {"require": require, "also_any": also, "weight": weight}


def _parse_keywords_md(text: str) -> dict[str, dict]:
    """Parse prompts/routing-keywords.md into routes{name: {phrases, combo_any, weight_default}}."""
    routes: dict[str, dict] = {}
    sections = list(_SECTION_RE.finditer(text))
    for i, match in enumerate(sections):
        name = match.group(1).lower()
        start = match.end()
        end = sections[i + 1].start() if i + 1 < len(sections) else len(text)
        block = text[start:end]

        wd_m = _WEIGHT_DEFAULT_RE.search(block)
        weight_default = float(wd_m.group(1)) if wd_m else 2.0

        phrases: list[dict] = []
        combos: list[dict] = []
        mode = "phrases"
        for line in block.splitlines():
            sub = _SUBSECTION_RE.match(line.strip())
            if sub:
                heading = sub.group(1).lower()
                if heading.startswith("phrase"):
                    mode = "phrases"
                elif heading.startswith("combo"):
                    mode = "combos"
                continue
            if mode == "phrases":
                parsed = _parse_phrase_line(line, weight_default)
                if parsed:
                    phrases.append(parsed)
            else:
                parsed_c = _parse_combo_line(line)
                if parsed_c:
                    combos.append(parsed_c)

        routes[name] = {
            "weight_default": weight_default,
            "phrases": phrases,
            "combo_any": combos,
        }
    return routes


@lru_cache(maxsize=4)
def _load_routes(keywords_rel: str) -> dict[str, dict]:
    path = ROOT / keywords_rel
    if not path.exists():
        return {}
    return _parse_keywords_md(path.read_text(encoding="utf-8"))


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", (text or "")).lower()


def _score_route(text_norm: str, route_cfg: dict) -> tuple[float, list[str]]:
    score = 0.0
    matched: list[str] = []
    for phrase in route_cfg.get("phrases") or []:
        t = _normalize(str(phrase.get("text", "")))
        if not t:
            continue
        if t in text_norm:
            w = float(phrase.get("weight", route_cfg.get("weight_default", 2)))
            score += w
            matched.append(t)
    for combo in route_cfg.get("combo_any") or []:
        req = [_normalize(x) for x in (combo.get("require") or [])]
        also = [_normalize(x) for x in (combo.get("also_any") or [])]
        if req and all(r in text_norm for r in req) and any(a in text_norm for a in also):
            w = float(combo.get("weight", 4))
            score += w
            matched.append("combo:" + "+".join(req))
    return score, matched


def route_hint(text: str, use_llm: bool | None = None) -> RouteHintResult:
    """
    Local weighted lexicon router (deterministic).
    Keywords from prompts/routing-keywords.md; policy from config/routing.yaml.
    Optional LLM refine uses FAST FREE model only (never deep/main).
    """
    cfg = _load_routing_policy()
    keywords_rel = str(cfg.get("keywords_file") or "prompts/routing-keywords.md")
    routes_cfg = _load_routes(keywords_rel)
    text_norm = _normalize(text)

    scores: dict[str, float] = {}
    all_matched: list[str] = []
    for name, rcfg in routes_cfg.items():
        s, m = _score_route(text_norm, rcfg or {})
        scores[name] = s
        all_matched.extend(f"{name}:{x}" for x in m)

    if not scores:
        return RouteHintResult(str(cfg.get("default_route", "commerce")), {}, 0.0, "default", [])

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_name, best_score = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = float(cfg.get("tie_margin", 1.0))
    priority = list(cfg.get("priority_order") or ["support", "wma", "commerce"])

    if best_score <= 0:
        route = str(cfg.get("default_route", "commerce"))
        method = "default"
        conf = 0.0
    elif best_score - second <= margin:
        candidates = [n for n, s in ranked if best_score - s <= margin and s > 0]
        route = next((p for p in priority if p in candidates), best_name)
        method = "weighted_lexicon_tiebreak"
        conf = best_score
    else:
        route = best_name
        method = "weighted_lexicon"
        conf = best_score

    refine = cfg.get("llm_refine") or {}
    enable_llm = refine.get("enabled", False) if use_llm is None else use_llm
    threshold = float(refine.get("conf_threshold", 2.5))
    if enable_llm and conf < threshold:
        llm_route = _llm_refine(text, list(routes_cfg.keys()), refine)
        if llm_route in routes_cfg:
            return RouteHintResult(llm_route, scores, conf, "llm_refine", all_matched)

    return RouteHintResult(route, scores, conf, method, all_matched)


def _llm_refine(text: str, agents: list[str], refine: dict) -> str | None:
    """Uses dedicated fast_free model id only — must not call deep model."""
    try:
        from runtime.path_router import _load_yaml, resolve_model_id

        models = _load_yaml("config/models.yaml")
        ref = refine.get("model_ref", "fast_free")
        model_id = resolve_model_id(models, ref)
        deep_id = resolve_model_id(models, "default_standard")
        if model_id == deep_id:
            model_id = os.getenv("MODEL_FAST_FREE_FALLBACK", "llama-3.1-8b-instant")

        prompt_path = ROOT / "prompts" / "sys" / "route.md"
        system = (
            prompt_path.read_text(encoding="utf-8")
            if prompt_path.exists()
            else "Classify into one agent id. Reply with only the id."
        )
        system = system.replace("{{agents}}", ", ".join(agents))

        if not os.getenv("AGENTROUTER_API_KEY") and not os.getenv("LLM_API_KEY"):
            return None

        import asyncio

        from client import llm_client

        async def _call():
            return await llm_client.generate_json(
                model=model_id,
                messages=[{"role": "user", "content": text}],
                system=system,
                max_tokens=32,
            )

        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                return None
            data = loop.run_until_complete(_call())
        except Exception:
            data = asyncio.run(_call())
        agent = (data or {}).get("agent") or (data or {}).get("route")
        return str(agent).strip().lower() if agent else None
    except Exception:
        return None


def route_hint_label(text: str) -> str:
    return route_hint(text).route


def clear_keyword_cache() -> None:
    _load_routes.cache_clear()
