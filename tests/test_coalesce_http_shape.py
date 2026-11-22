"""Superseded response shape helpers (no live LLM)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime import coalesce as coal  # noqa: E402


def test_client_action_skip_documented_via_clear_single():
    """Single push + settle yields execute (skip_hold tested at orchestrator)."""

    async def _run():
        sid = "py-coal-single"
        coal.clear(sid)
        g = coal.push(sid, "only one", "9")
        d = await coal.settle(sid, g)
        assert d["kind"] == "execute"
        assert d["merged_input"] == "only one"
        coal.clear(sid)

    asyncio.get_event_loop().run_until_complete(_run())
