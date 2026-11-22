"""Product-inquiry follow-up tools — schedule / cancel / dispatch due reminders."""

from __future__ import annotations

from typing import Any, Optional

from runtime.followup_scheduler import (
    cancel_followups_for_conversation,
    dispatch_due_reminders,
    schedule_product_inquiry_followup,
)


async def schedule_inquiry_followup(
    tenant_id: str,
    conversation_id: str,
    product_name: str,
    channel: str = "conversation_origin",
    product_sku: Optional[str] = None,
    customer_id: Optional[str] = None,
    followup_enabled: bool = True,
    followup_window: str = "2h",
    followup_message: Optional[str] = None,
    lang: str = "banglish",
    **kwargs: Any,
) -> dict:
    overrides = {
        "followup_enabled": followup_enabled,
        "followup_window": followup_window,
        "followup_message": followup_message,
    }
    return schedule_product_inquiry_followup(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        channel=channel,
        product_name=product_name,
        product_sku=product_sku,
        customer_id=customer_id,
        overrides=overrides,
        lang=lang,
    )


async def cancel_inquiry_followup(conversation_id: str, reason: str = "customer_reply", **kwargs: Any) -> dict:
    n = cancel_followups_for_conversation(conversation_id, reason=reason)
    return {"ok": True, "cancelled": n, "reason": reason}


async def dispatch_inquiry_followups(**kwargs: Any) -> dict:
    return await dispatch_due_reminders(**kwargs)
