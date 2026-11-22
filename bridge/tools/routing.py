from __future__ import annotations

from typing import Any


def list_agents(ctx: dict[str, Any]) -> dict:
    agents = ctx["config"].agent_defs()
    return {
        "agents": [
            {"id": k, "description": v.get("description", ""), "prompt": v.get("prompt")}
            for k, v in agents.items()
        ]
    }


def route_to_agent(ctx: dict[str, Any], agent_id: str, brief: str = "") -> dict:
    agents = ctx["config"].agent_defs()
    if agent_id not in agents:
        return {"ok": False, "error": "unknown_agent", "agent_id": agent_id}
    return {"ok": True, "agent_id": agent_id, "brief": brief, "def": agents[agent_id]}
