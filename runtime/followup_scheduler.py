"""Product-inquiry follow-up scheduler — enqueue / cancel / dispatch via Core outbound."""

from __future__ import annotations

import time
import uuid
from typing import Any

from runtime.commerce_policy import followup_policy


def _memory():
    try:
        from bridge.memory import get_agent_memory

        return get_agent_memory()
    except Exception:
        return None


_PENDING: dict[str, dict[str, Any]] = {}


def schedule_product_inquiry_followup(
    *,
    tenant_id: str,
    conversation_id: str,
    channel: str,
    product_name: str,
    product_sku: str | None = None,
    customer_id: str | None = None,
    overrides: dict[str, Any] | None = None,
    lang: str = "banglish",
) -> dict[str, Any]:
    policy = followup_policy(overrides)
    if not policy["enabled"]:
        return {"ok": False, "skipped": True, "reason": "followup_disabled"}

    allowed = policy["allowed_channels"]
    if allowed and channel and channel not in allowed and channel != "conversation_origin":
        return {"ok": False, "skipped": True, "reason": "channel_not_allowed", "channel": channel}

    templates = policy["templates"]
    body = templates.get("custom") or templates.get(lang) or templates.get("banglish") or templates.get("en")
    body = (body or "").replace("{{product_name}}", product_name or "the product")

    reminder_id = str(uuid.uuid4())
    due_at = time.time() + int(policy["delay_seconds"])
    record = {
        "id": reminder_id,
        "tenant_id": tenant_id,
        "conversation_id": conversation_id,
        "channel": channel or "conversation_origin",
        "product_name": product_name,
        "product_sku": product_sku,
        "customer_id": customer_id,
        "message": body,
        "due_at": due_at,
        "window": policy["window"],
        "status": "scheduled",
        "created_at": time.time(),
    }
    _PENDING[reminder_id] = record
    mem = _memory()
    if mem:
        mem.remember(f"followup:scheduled:{reminder_id}:{conversation_id}:{product_sku or product_name}")
    return {"ok": True, "reminder": record}


def cancel_followups_for_conversation(conversation_id: str, reason: str = "customer_reply") -> int:
    n = 0
    for _rid, rec in list(_PENDING.items()):
        if rec.get("conversation_id") == conversation_id and rec.get("status") == "scheduled":
            rec["status"] = "cancelled"
            rec["cancel_reason"] = reason
            n += 1
            mem = _memory()
            if mem:
                mem.remember(f"followup:cancelled:{_rid}:{reason}")
    return n


def due_reminders(now: float | None = None) -> list[dict[str, Any]]:
    t = now if now is not None else time.time()
    return [r for r in _PENDING.values() if r.get("status") == "scheduled" and float(r.get("due_at", 0)) <= t]


async def dispatch_due_reminders(**kwargs: Any) -> dict[str, Any]:
    """Send due reminders via Core internal messaging outbound."""
    from tools.ext.outbound import send_conversation_message

    due = due_reminders()
    sent: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for rec in due:
        result = await send_conversation_message(
            conversation_id=str(rec["conversation_id"]),
            channel=str(rec.get("channel") or "conversation_origin"),
            body=str(rec.get("message") or ""),
            tenant_id=str(rec.get("tenant_id") or "default"),
            meta={
                "reminder_id": rec["id"],
                "product_name": rec.get("product_name"),
                "product_sku": rec.get("product_sku"),
                "source": "product_inquiry_followup",
            },
        )
        if result.get("ok"):
            rec["status"] = "sent"
            rec["sent_at"] = time.time()
            rec["outbound"] = result
            sent.append({"id": rec["id"], "channel": rec["channel"], "conversation_id": rec["conversation_id"]})
            mem = _memory()
            if mem:
                mem.remember(f"followup:sent:{rec['id']}")
        else:
            rec["status"] = "send_failed"
            rec["outbound"] = result
            failed.append({"id": rec["id"], "error": result.get("error") or result.get("status")})
            mem = _memory()
            if mem:
                mem.remember(f"followup:send_failed:{rec['id']}")
    return {"ok": len(failed) == 0, "dispatched": len(sent), "failed": len(failed), "items": sent, "errors": failed}
