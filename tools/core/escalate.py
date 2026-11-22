from __future__ import annotations

from typing import Any, Dict, Optional


async def escalate_to_human(
    reason: str,
    conversation_id: Optional[str] = None,
    urgency: str = "normal",
    metadata: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> dict:
    conv_id = conversation_id or kwargs.get("thread_id") or "thread_default"
    return {
        "escalated": True,
        "reason": reason,
        "conversation_id": conv_id,
        "urgency": urgency,
        "ticket_status": "queued_for_human_review",
        "metadata": metadata or {},
    }
