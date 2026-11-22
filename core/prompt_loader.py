import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


class PythonPromptManager:
    """
    Dynamic prompt loader shared with the Rust engine.
    Resolves logical keys via prompts/map.json → short folder paths (role/, tool/, sys/, …).
    """

    def __init__(self, base_dir: str = "prompts"):
        self.base_dir = Path(base_dir)
        self.cache: Dict[str, str] = {}
        self.key_paths: Dict[str, str] = {}
        self._load_map()

    def _map_candidates(self) -> list[Path]:
        return [
            self.base_dir / "map.json",
            Path("prompts") / "map.json",
            Path("agent/prompts") / "map.json",
        ]

    def _load_map(self) -> None:
        for p in self._map_candidates():
            if p.exists():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    keys = data.get("keys") or {}
                    for key, meta in keys.items():
                        if isinstance(meta, dict) and meta.get("path"):
                            self.key_paths[key] = meta["path"]
                    return
                except Exception:
                    pass

    def _resolve_paths(self, prompt_name: str) -> list[Path]:
        paths: list[Path] = []
        rel = self.key_paths.get(prompt_name)
        if rel:
            paths.extend(
                [
                    self.base_dir / rel,
                    Path("prompts") / rel,
                    Path("agent/prompts") / rel,
                ]
            )
        # Legacy flat names
        paths.extend(
            [
                self.base_dir / f"{prompt_name}.prompt.md",
                Path("prompts") / f"{prompt_name}.prompt.md",
                Path("agent/prompts") / f"{prompt_name}.prompt.md",
            ]
        )
        return paths

    def resolve_path(self, prompt_name: str) -> Optional[Path]:
        """Return the on-disk path for a logical key (for debugging / docs)."""
        for p in self._resolve_paths(prompt_name):
            if p.exists():
                return p
        return None

    def load_template(self, prompt_name: str) -> str:
        if prompt_name in self.cache:
            return self.cache[prompt_name]

        for p in self._resolve_paths(prompt_name):
            if p.exists():
                try:
                    content = p.read_text(encoding="utf-8")
                    self.cache[prompt_name] = content
                    return content
                except Exception:
                    pass

        if prompt_name != "fallback":
            fallback = self.load_template("fallback")
            self.cache[prompt_name] = fallback
            return fallback

        return ""

    def render(self, prompt_name: str, context: Optional[Dict[str, Any]] = None) -> str:
        raw = self.load_template(prompt_name)
        ctx = context or {}

        default_ctx = self._load_default_context()
        merged = {**default_ctx, **ctx}

        rendered = raw
        replacements = [
            ("{{business_name}}", str(merged.get("business_name", ""))),
            ("{{currency}}", str(merged.get("currency", "BDT"))),
            ("{{operating_market}}", str(merged.get("operating_market", "Bangladesh"))),
            ("{{store_locations}}", str(merged.get("store_locations", ""))),
            ("{{operating_hours}}", str(merged.get("operating_hours", ""))),
            ("{{support_phone}}", str(merged.get("support_phone", ""))),
            ("{{support_email}}", str(merged.get("support_email", ""))),
            ("{{delivery_fee_inside}}", str(merged.get("delivery_fee_inside", "60.0"))),
            ("{{delivery_fee_outside}}", str(merged.get("delivery_fee_outside", "120.0"))),
            ("{{return_policy}}", str(merged.get("return_policy", ""))),
            ("{{wholesale_threshold}}", str(merged.get("wholesale_threshold", "50"))),
            ("{{mfs_accounts}}", str(merged.get("mfs_accounts", ""))),
            ("{{default_lead_time_days}}", str(merged.get("default_lead_time_days", "5"))),
            ("{{safety_stock_days}}", str(merged.get("safety_stock_days", "3"))),
            ("{{max_discount_percent}}", str(merged.get("max_discount_percent", "15"))),
            ("{{max_auto_refund_limit}}", str(merged.get("max_auto_refund_limit", "1000.0"))),
        ]

        for k, v in replacements:
            rendered = rendered.replace(k, v)

        custom_instructions = merged.get("custom_instructions")
        if custom_instructions:
            rendered = rendered.replace("{{#if custom_instructions}}", "").replace("{{/if}}", "")
            rendered = rendered.replace("{{custom_instructions}}", str(custom_instructions))
        else:
            if "{{#if custom_instructions}}" in rendered and "{{/if}}" in rendered:
                start = rendered.find("{{#if custom_instructions}}")
                end = rendered.find("{{/if}}") + len("{{/if}}")
                rendered = rendered[:start] + rendered[end:]

        tagline = merged.get("business_tagline")
        if tagline:
            rendered = rendered.replace("{{#if business_tagline}}", "").replace("{{/if}}", "")
            rendered = rendered.replace("{{business_tagline}}", str(tagline))
        else:
            if "{{#if business_tagline}}" in rendered and "{{/if}}" in rendered:
                start = rendered.find("{{#if business_tagline}}")
                end = rendered.find("{{/if}}") + len("{{/if}}")
                rendered = rendered[:start] + rendered[end:]

        return rendered

    def _load_default_context(self) -> Dict[str, Any]:
        paths = [
            self.base_dir / "ctx" / "default.json",
            Path("prompts/ctx/default.json"),
            Path("agent/prompts/ctx/default.json"),
            self.base_dir / "default_context.json",
            Path("prompts/default_context.json"),
            Path("agent/prompts/default_context.json"),
        ]
        # Prefer map.json path when present
        mapped = self.key_paths.get("default_context")
        if mapped:
            paths = [
                self.base_dir / mapped,
                Path("prompts") / mapped,
                Path("agent/prompts") / mapped,
            ] + paths

        for p in paths:
            if p.exists():
                try:
                    return json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pass
        return {}


prompt_manager = PythonPromptManager()
