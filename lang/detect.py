from __future__ import annotations

import re
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import yaml

_BN_RE = re.compile(r"[\u0980-\u09FF]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z']+")


@dataclass
class DetectionResult:
    lang: str  # bn | en | mix
    confidence: float
    latency_ms: float
    script_bn_ratio: float
    banglish_hits: int
    english_hits: int
    tags: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _lexicon_path() -> Path:
    return Path(__file__).resolve().parent / "lexicon.yaml"


def _load_lexicon() -> dict[str, set[str]]:
    raw = yaml.safe_load(_lexicon_path().read_text(encoding="utf-8")) or {}
    return {
        "banglish": {t.lower() for t in raw.get("banglish", [])},
        "english": {t.lower() for t in raw.get("english_hints", [])},
    }


_LEX = None


def _lex() -> dict[str, set[str]]:
    global _LEX
    if _LEX is None:
        _LEX = _load_lexicon()
    return _LEX


def detect_language(text: str) -> DetectionResult:
    """Heuristic BD code-switch detector. See lang/DESIGN.md."""
    t0 = time.perf_counter()
    text = text or ""
    letters = [c for c in text if c.isalpha() or _BN_RE.match(c)]
    bn_chars = len(_BN_RE.findall(text))
    total = max(len(letters), 1)
    bn_ratio = bn_chars / total

    words = [w.lower() for w in _LATIN_WORD_RE.findall(text)]
    lex = _lex()
    banglish_hits = sum(1 for w in words if w in lex["banglish"])
    english_hits = sum(1 for w in words if w in lex["english"])

    tags: list[str] = []
    if bn_chars:
        tags.append("script_bn")
    if words:
        tags.append("script_latn")
    if english_hits:
        tags.append("has_product_en")

    # Decision
    if bn_ratio >= 0.55 and banglish_hits == 0 and len(words) <= 2:
        lang, conf = "bn", min(0.99, 0.6 + bn_ratio * 0.4)
    elif bn_chars and words:
        lang, conf = "mix", 0.9
    elif banglish_hits >= 1 and (banglish_hits + english_hits) >= 1:
        # Romanized Bangla and/or product English → mix (BD default chat)
        lang = "mix"
        conf = min(0.95, 0.55 + 0.08 * banglish_hits)
    elif banglish_hits >= 2:
        lang, conf = "mix", min(0.95, 0.5 + 0.1 * banglish_hits)
    elif english_hits >= 2 and banglish_hits == 0 and bn_chars == 0:
        lang, conf = "en", min(0.9, 0.5 + 0.1 * english_hits)
    elif bn_ratio >= 0.4:
        lang, conf = "bn", 0.7
    elif words and banglish_hits == 0 and bn_chars == 0:
        # Latin-only without lexicon hits — weak English
        lang, conf = "en", 0.55
    else:
        lang, conf = "mix", 0.5

    # Single strong Banglish token like "dam koto" 
    if banglish_hits >= 1 and bn_chars == 0:
        lang = "mix"
        conf = max(conf, 0.75)

    ms = (time.perf_counter() - t0) * 1000
    return DetectionResult(
        lang=lang,
        confidence=round(conf, 3),
        latency_ms=round(ms, 3),
        script_bn_ratio=round(bn_ratio, 3),
        banglish_hits=banglish_hits,
        english_hits=english_hits,
        tags=tags,
    )
