"""Python session coalesce parity tests."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime import coalesce as coal  # noqa: E402


def test_newer_generation_supersedes():
    async def _run():
        sid = "py-coal-test"
        coal.clear(sid)
        g1 = coal.push(sid, "first", "1")
        g2 = coal.push(sid, "second", "2")
        assert g2 > g1
        d1 = await coal.settle(sid, g1)
        assert d1["kind"] == "superseded"
        d2 = await coal.settle(sid, g2)
        assert d2["kind"] == "execute"
        assert "first" in d2["merged_input"]
        assert "second" in d2["merged_input"]
        coal.clear(sid)

    asyncio.get_event_loop().run_until_complete(_run())
