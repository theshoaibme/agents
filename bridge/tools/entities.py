from __future__ import annotations

from typing import Any


def propose_entity_create(
    ctx: dict[str, Any],
    entity_type: str,
    payload: dict | None = None,
    confirmed: bool = False,
) -> dict:
    payload = payload or {}
    if not confirmed:
        return {
            "ok": False,
            "needs_confirm": True,
            "action": "propose_entity_create",
            "entity_type": entity_type,
            "payload": payload,
            "message": "Confirm to create this entity via API (no direct DB).",
        }
    # Jam: record proposal only; production would call Laravel entity APIs
    store = ctx.setdefault("pending_entities", [])
    item = {"entity_type": entity_type, "payload": payload, "status": "created_jam_stub"}
    store.append(item)
    return {"ok": True, "entity": item}
