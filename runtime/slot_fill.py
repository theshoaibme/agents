"""Create-client slot fill — call portal_crud without LLM stall."""

from __future__ import annotations

import re
from typing import Any, Optional

_EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b")
_PHONE_RE = re.compile(r"(?i)(?:\+?88)?01[3-9]\d{8}|\+?\d{10,15}")
_INTENT = (
    "create the profile",
    "create a profile",
    "create client",
    "create a client",
    "new client",
    "client profile",
    "client's name",
    "client’s name",
    "share the client",
    "নতুন ক্লায়েন্ট",
    "ক্লায়েন্ট তৈরি",
    "প্রোফাইল তৈরি",
)


def _recent_blob(ctx: dict[str, Any]) -> str:
    arr = ctx.get("recent_chat")
    if not isinstance(arr, list) and isinstance(ctx.get("session_profile"), dict):
        arr = ctx["session_profile"].get("recent_chat")
    if not isinstance(arr, list):
        return ""
    parts = []
    for row in arr:
        if isinstance(row, dict):
            parts.append(str(row.get("content") or row.get("text") or ""))
    return "\n".join(parts)


def create_client_intent(ctx: dict[str, Any], user_input: str) -> bool:
    blob = f"{_recent_blob(ctx)}\n{user_input}".lower()
    normalized = blob.replace("crete", "create").replace("clinet", "client")
    return any(n in normalized or n in blob for n in _INTENT)


def ask_for_client_slots_message(reply_lang: str = "en") -> str:
    if reply_lang == "bn":
        return "ঠিক আছে — ক্লায়েন্টের নাম এবং ইমেইল বা ফোন নম্বর দিন, প্রোফাইল তৈরি করব।"
    if reply_lang == "mix":
        return "Okay — client এর name আর email বা phone দিন, profile create করব।"
    return (
        "Sure — please share the client's name and email address or phone number "
        "so I can create the profile."
    )


def extract_client_slots(user_input: str) -> Optional[dict[str, Any]]:
    email_m = _EMAIL_RE.search(user_input or "")
    phone_m = _PHONE_RE.search(user_input or "")
    if not email_m and not phone_m:
        return None
    name_src = user_input
    if email_m:
        name_src = name_src.replace(email_m.group(0), " ")
    if phone_m:
        name_src = name_src.replace(phone_m.group(0), " ")
    for noise in ("email", "emaile", "mail", "phone", "number", "contact", "and", "with", "is"):
        name_src = re.sub(rf"(?i)\b{re.escape(noise)}\b", " ", name_src)
    name = " ".join(name_src.split()).strip()
    if len(name) < 2 or len(name) > 80:
        return None
    payload: dict[str, Any] = {"name": name}
    if email_m:
        payload["email"] = email_m.group(0).lower()
    else:
        payload["email"] = f"{name.lower().replace(' ', '.')}@placeholder.local"
    if phone_m:
        payload["phone"] = "".join(c for c in phone_m.group(0) if c.isdigit() or c == "+")
    else:
        payload["phone"] = "00000000000"
    return payload
