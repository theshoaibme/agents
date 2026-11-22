"""
Unified Multi-Model Provider Router.

Supports AgentRouter (/v1/messages), OpenAI-compatible (/v1/chat/completions
for OpenAI, Groq, DeepSeek, Ollama), and Google Gemini (:generateContent),
with per-request provider/model overrides and automatic fallback chains.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx
import yaml

from config import settings

logger = logging.getLogger("bms.providers")

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class ModelSpec:
    ref: str
    provider: str
    protocol: str
    model_id: str
    base_url: str
    api_key: str
    timeout_s: float = 45.0
    fallback_ref: Optional[str] = None
    capabilities: List[str] = field(default_factory=lambda: ["text", "json"])
    path: str = "deep"
    cost_tier: str = "standard"


class ProviderAdapter:
    """Normalizes request/response formatting across LLM protocols."""

    @staticmethod
    def build_headers(spec: ModelSpec) -> Dict[str, str]:
        if spec.protocol == "anthropic":
            return {
                "Authorization": f"Bearer {spec.api_key}",
                "x-api-key": spec.api_key,
                "User-Agent": settings.AGENTROUTER_USER_AGENT,
                "x-app": settings.AGENTROUTER_APP_HEADER,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        if spec.protocol == "gemini":
            return {"Content-Type": "application/json", "Accept": "application/json"}
        # OpenAI-compatible (OpenAI, Groq, Ollama, DeepSeek, OpenCode Zen)
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if spec.provider == "opencode":
            headers["User-Agent"] = "opencode/1.0"
        if spec.api_key:
            headers["Authorization"] = f"Bearer {spec.api_key}"
        return headers

    @staticmethod
    def build_url(spec: ModelSpec, stream: bool = False) -> str:
        base = spec.base_url.rstrip("/")
        if spec.protocol == "anthropic":
            return f"{base}/messages"
        if spec.protocol == "gemini":
            action = "streamGenerateContent" if stream else "generateContent"
            sep = "&" if "?" in base else "?"
            return f"{base}/models/{spec.model_id}:{action}?key={spec.api_key}" if spec.api_key else f"{base}/models/{spec.model_id}:{action}"
        return f"{base}/chat/completions"

    @staticmethod
    def build_payload(
        spec: ModelSpec,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = 0.7,
        stream: bool = False,
    ) -> Dict[str, Any]:
        tokens = max_tokens or settings.MAX_TOKENS_DEFAULT
        if spec.protocol == "anthropic":
            payload: Dict[str, Any] = {
                "model": spec.model_id,
                "messages": messages,
                "max_tokens": tokens,
            }
            if stream:
                payload["stream"] = True
            if temperature is not None and not any(k in spec.model_id.lower() for k in ("sol", "astra", "reason", "6.1")):
                payload["temperature"] = temperature
            if system:
                payload["system"] = system
            return payload

        if spec.protocol == "gemini":
            contents = [
                {
                    "role": "model" if m.get("role") == "assistant" else "user",
                    "parts": [{"text": m.get("content", "")}],
                }
                for m in messages
            ]
            payload = {
                "contents": contents,
                "generationConfig": {"maxOutputTokens": tokens},
            }
            if temperature is not None:
                payload["generationConfig"]["temperature"] = temperature
            if system:
                payload["systemInstruction"] = {"parts": [{"text": system}]}
            return payload

        # OpenAI-compatible
        oai_msgs: List[Dict[str, str]] = []
        if system:
            oai_msgs.append({"role": "system", "content": system})
        oai_msgs.extend(messages)
        payload = {
            "model": spec.model_id,
            "messages": oai_msgs,
            "max_tokens": tokens,
            "stream": stream,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        return payload

    @staticmethod
    def extract_text(protocol: str, data: Dict[str, Any]) -> str:
        if protocol == "anthropic":
            blocks = data.get("content", [])
            return "".join(
                b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("text")
            )
        if protocol == "gemini":
            candidates = data.get("candidates") or []
            if candidates:
                parts = (candidates[0].get("content") or {}).get("parts") or []
                return "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            return ""
        choices = data.get("choices") or []
        if choices:
            msg = choices[0].get("message") or {}
            return str(msg.get("content") or "")
        return ""


class ModelRouter:
    """Loads config/models.yaml and routes requests across any configured provider."""

    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = config_path or (ROOT / "config" / "models.yaml")

    def _load_cfg(self) -> Dict[str, Any]:
        if not self.config_path.exists():
            return {}
        return yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}

    def list_models(self) -> List[Dict[str, Any]]:
        cfg = self._load_cfg()
        models = cfg.get("models") or {}
        providers = cfg.get("providers") or {}
        out: List[Dict[str, Any]] = []
        for ref, meta in models.items():
            prov_name = meta.get("provider", "agentrouter")
            prov = providers.get(prov_name) or {}
            id_env = meta.get("id_env")
            model_id = (os.getenv(id_env) if id_env else None) or meta.get("default_id", "")
            key_env = prov.get("api_key_env", "AGENTROUTER_API_KEY")
            configured = bool(os.getenv(key_env)) or prov_name == "ollama"
            out.append({
                "ref": ref,
                "id": model_id,
                "provider": prov_name,
                "protocol": prov.get("protocol", "anthropic"),
                "path": meta.get("path", "deep"),
                "cost_tier": meta.get("cost_tier", "standard"),
                "capabilities": meta.get("capabilities", ["text"]),
                "fallback_ref": meta.get("fallback_ref"),
                "configured": configured,
            })
        return out

    def resolve(self, model_or_ref: Optional[str] = None, provider_override: Optional[str] = None) -> ModelSpec:
        cfg = self._load_cfg()
        models = cfg.get("models") or {}
        providers = cfg.get("providers") or {}

        # Support "provider/model_id" shorthand (e.g., "gemini/gemini-2.5-flash")
        explicit_provider = provider_override
        target = (model_or_ref or "default_fast").strip()
        if "/" in target and target not in models:
            explicit_provider, target = target.split("/", 1)

        # Match by ref or by model_id
        matched_ref = target if target in models else None
        if not matched_ref:
            for ref, meta in models.items():
                env_id = os.getenv(meta.get("id_env", "")) if meta.get("id_env") else None
                if target in (meta.get("default_id"), env_id):
                    matched_ref = ref
                    break

        meta = models.get(matched_ref or "", {})
        prov_name = explicit_provider or meta.get("provider") or "agentrouter"
        prov = providers.get(prov_name) or {}
        protocol = prov.get("protocol", "anthropic" if prov_name == "agentrouter" else "openai")

        base_env = prov.get("base_url_env", "AGENTROUTER_BASE_URL")
        key_env = prov.get("api_key_env", "AGENTROUTER_API_KEY")
        base_url = os.getenv(base_env) or prov.get("default_base_url") or settings.AGENTROUTER_BASE_URL
        api_key = os.getenv(key_env) or (settings.AGENTROUTER_API_KEY if prov_name == "agentrouter" else "")

        id_env = meta.get("id_env")
        model_id = (os.getenv(id_env) if id_env else None) or meta.get("default_id") or target

        return ModelSpec(
            ref=matched_ref or target,
            provider=prov_name,
            protocol=protocol,
            model_id=model_id,
            base_url=base_url.rstrip("/"),
            api_key=api_key,
            timeout_s=float(meta.get("timeout_ms", 45000)) / 1000.0,
            fallback_ref=meta.get("fallback_ref"),
            capabilities=list(meta.get("capabilities") or ["text", "json"]),
            path=meta.get("path", "deep"),
            cost_tier=meta.get("cost_tier", "standard"),
        )

    async def generate_message(
        self,
        model: str,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = 0.7,
        provider: Optional[str] = None,
    ) -> str:
        visited: set[str] = set()
        current_target: Optional[str] = model
        current_provider: Optional[str] = provider
        last_err: Optional[Exception] = None

        while current_target and current_target not in visited:
            visited.add(current_target)
            spec = self.resolve(current_target, current_provider)
            url = ProviderAdapter.build_url(spec, stream=False)
            headers = ProviderAdapter.build_headers(spec)
            payload = ProviderAdapter.build_payload(spec, messages, system, max_tokens, temperature, stream=False)
            try:
                async with httpx.AsyncClient(timeout=spec.timeout_s) as client:
                    resp = await client.post(url, headers=headers, json=payload)
                    if resp.status_code != 200:
                        raise RuntimeError(f"{spec.provider} ({spec.model_id}) failed {resp.status_code}: {resp.text[:300]}")
                    return ProviderAdapter.extract_text(spec.protocol, resp.json())
            except Exception as exc:
                last_err = exc
                logger.warning("Model %s (%s) failed, checking fallback: %s", spec.model_id, spec.provider, exc)
                current_target = spec.fallback_ref
                current_provider = None

        raise RuntimeError(f"All model attempts failed: {last_err}")

    async def stream_message(
        self,
        model: str,
        messages: List[Dict[str, str]],
        system: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = 0.7,
        provider: Optional[str] = None,
    ) -> AsyncIterator[str]:
        """Yields text chunks via SSE when supported, or falls back to single-chunk generation."""
        spec = self.resolve(model, provider)
        if spec.protocol == "openai":
            url = ProviderAdapter.build_url(spec, stream=True)
            headers = ProviderAdapter.build_headers(spec)
            payload = ProviderAdapter.build_payload(spec, messages, system, max_tokens, temperature, stream=True)
            async with httpx.AsyncClient(timeout=spec.timeout_s) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code == 200:
                        async for line in resp.aiter_lines():
                            if not line.startswith("data: "):
                                continue
                            raw = line[6:].strip()
                            if raw == "[DONE]":
                                break
                            try:
                                chunk = json.loads(raw)
                                delta = ((chunk.get("choices") or [{}])[0].get("delta") or {}).get("content")
                                if delta:
                                    yield delta
                            except json.JSONDecodeError:
                                continue
                        return
        text = await self.generate_message(model, messages, system, max_tokens, temperature, provider)
        if text:
            yield text


model_router = ModelRouter()
