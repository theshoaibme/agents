from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


def _agent_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class BridgeConfig:
    root: Path
    settings: dict[str, Any] = field(default_factory=dict)
    agents: dict[str, Any] = field(default_factory=dict)
    models: dict[str, Any] = field(default_factory=dict)
    tools: dict[str, Any] = field(default_factory=dict)
    sandbox: dict[str, Any] = field(default_factory=dict)

    def path(self, relative: str) -> Path:
        return self.root / relative

    def agent_defs(self) -> dict[str, Any]:
        return self.agents.get("agents", {})

    def routing_hints(self) -> dict[str, str]:
        return self.agents.get("routing", {}).get("hints", {})


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping in {path}")
    return data


def load_bridge_config(root: Path | None = None) -> BridgeConfig:
    root = root or _agent_root()
    settings = _read_yaml(root / "config" / "settings.yaml")
    paths = settings.get("paths", {})

    def resolve(key: str, default: str) -> Path:
        rel = paths.get(key, default)
        return root / rel

    return BridgeConfig(
        root=root,
        settings=settings,
        agents=_read_yaml(resolve("agents_config", "config/agents.yaml")),
        models=_read_yaml(resolve("models_config", "config/models.yaml")),
        tools=_read_yaml(resolve("tools_config", "config/tools.yaml")),
        sandbox=_read_yaml(resolve("sandbox_config", "config/sandbox.yaml")),
    )


def env_or(settings_key_path: list[str], env_name: str, default: str = "") -> str:
    val = os.getenv(env_name)
    if val:
        return val
    return default
