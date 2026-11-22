"""Unit tests for Code Mode agent bridge (no live Worker required)."""

from __future__ import annotations

import asyncio

from tools.ext.codemode import _normalize_result


def test_normalize_completed():
    out = _normalize_result(
        {"status": "completed", "executionId": "exec_1", "result": {"ok": True}, "logs": ["hi"]},
        "cms_1",
        "tok",
        "async () => 1",
    )
    assert out["ok"] is True
    assert out["execution_id"] == "exec_1"
    assert out["result"] == {"ok": True}


def test_normalize_paused_maps_needs_confirm():
    out = _normalize_result(
        {
            "status": "paused",
            "executionId": "exec_2",
            "pending": [{"seq": 1, "method": "bms_inventory_adjust"}],
            "confirmation_tickets": [
                {
                    "execution_id": "exec_2",
                    "seq": 1,
                    "confirmation_token": "mcp_abc",
                    "tool_name": "bms_inventory_adjust",
                }
            ],
            "needs_confirm": True,
        },
        "cms_2",
        "tok",
        "async () => bms.bms_inventory_adjust({})",
    )
    assert out["ok"] is False
    assert out["needs_confirm"] is True
    assert out["action"] == "codemode_run"
    assert out["confirmation_token"] == "mcp_abc"
    assert out["seq"] == 1


def test_codemode_status_disabled_without_core(monkeypatch):
    async def fake_get(*args, **kwargs):
        return {"ok": False, "error": "offline", "offline": True}

    monkeypatch.setattr("tools.ext.codemode.core_get", fake_get)

    from tools.ext.codemode import codemode_status

    result = asyncio.get_event_loop().run_until_complete(codemode_status())
    assert result["ok"] is False
    assert result.get("enabled") is False
