"""Pending confirm + recent_chat formatting (Python parity)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime import pending_confirm as pend  # noqa: E402


def test_is_affirmative():
    assert pend.is_affirmative("yes")
    assert pend.is_affirmative("OK")
    assert pend.is_affirmative("হ্যাঁ")
    assert not pend.is_affirmative("create client ABC")


def test_put_take_and_client_action():
    sid = "py:pending:1"
    pend.clear(sid)
    pend.put(
        sid,
        {
            "needs_confirm": True,
            "resource": "clients",
            "action": "create",
            "id": None,
            "payload": {"name": "ABC", "email": "abc@bms.com"},
            "permission": "clients.create",
        },
    )
    p = pend.take(sid)
    assert p is not None
    assert p["resource"] == "clients"
    ca = pend.as_client_action(p)
    assert ca["payload"]["confirm"] is True
    assert ca["payload"]["payload"]["email"] == "abc@bms.com"
    assert pend.take(sid) is None


def test_format_recent_chat():
    text = pend.format_recent_chat(
        {
            "recent_chat": [
                {"role": "assistant", "content": "Share name and email to create a profile."},
                {"role": "user", "content": "ABC and email abc@bms.com"},
            ]
        }
    )
    assert "[recent_chat]" in text
    assert "ABC" in text
    assert "create a profile" in text
    assert pend.format_recent_chat({}) == ""
