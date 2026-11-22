"""Stash portal_crud needs_confirm so typed yes can confirm without UI chips."""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

_TTL_SEC = 10 * 60
_LOCK = threading.Lock()
_STORE: dict[str, dict[str, Any]] = {}

_AFFIRMATIVE = frozenset(
    {
        "yes",
        "y",
        "ok",
        "okay",
        "confirm",
        "confirmed",
        "sure",
        "do it",
        "go ahead",
        "হ্যাঁ",
        "হ্যা",
        "হা",
        "ঠিক আছে",
        "ঠিকআছে",
        "করে দাও",
        "করেদাও",
        "অকে",
        "ওকে",
    }
)


def is_affirmative(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t or len(t) > 48:
        return False
    if t in _AFFIRMATIVE or t == "yes.":
        return True
    return t.startswith("yes ") or t.startswith("ok ")


def _purge(now: float | None = None) -> None:
    now = now if now is not None else time.monotonic()
    dead = [k for k, v in _STORE.items() if now - float(v.get("_at", 0)) > _TTL_SEC]
    for k in dead:
        _STORE.pop(k, None)


def put(session_id: str, tool_res: dict[str, Any]) -> None:
    if not session_id:
        return
    resource = str(tool_res.get("resource") or "").strip()
    action = str(tool_res.get("action") or "").strip()
    if not resource or not action:
        return
    with _LOCK:
        _purge()
        _STORE[session_id] = {
            "resource": resource,
            "action": action,
            "id": tool_res.get("id"),
            "payload": tool_res.get("payload") if isinstance(tool_res.get("payload"), dict) else {},
            "permission": tool_res.get("permission"),
            "_at": time.monotonic(),
        }


def take(session_id: str) -> Optional[dict[str, Any]]:
    if not session_id:
        return None
    with _LOCK:
        _purge()
        return _STORE.pop(session_id, None)


def clear(session_id: str) -> None:
    if not session_id:
        return
    with _LOCK:
        _STORE.pop(session_id, None)


def as_client_action(pending: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "yes",
        "label": "Yes",
        "payload": {
            "confirm": True,
            "resource": pending.get("resource"),
            "action": pending.get("action"),
            "id": pending.get("id"),
            "payload": pending.get("payload") or {},
        },
    }


def format_recent_chat(ctx: dict[str, Any]) -> str:
    arr = ctx.get("recent_chat")
    if not isinstance(arr, list) and isinstance(ctx.get("session_profile"), dict):
        arr = ctx["session_profile"].get("recent_chat")
    if not isinstance(arr, list):
        return ""
    lines: list[str] = []
    for row in arr[-8:]:
        if not isinstance(row, dict):
            continue
        role = str(row.get("role") or "user")
        content = str(row.get("content") or row.get("text") or "").strip()
        if not content:
            continue
        lines.append(f"{role}: {content[:400]}")
    if not lines:
        return ""
    return "[recent_chat]\n" + "\n".join(lines) + "\n[/recent_chat]"
