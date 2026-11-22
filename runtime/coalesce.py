"""Per-session message coalesce — hold rapid executes, one LLM run (Python parity)."""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

HOLD_SECONDS = 1.2


@dataclass
class _Pending:
    generation: int
    input: str
    message_id: Optional[str] = None


@dataclass
class _Session:
    generation: int = 0
    pending: list[_Pending] = field(default_factory=list)
    last_push: float = 0.0


_lock = threading.Lock()
_sessions: dict[str, _Session] = {}


def push(session_id: str, text: str, message_id: Optional[str] = None) -> int:
    with _lock:
        st = _sessions.setdefault(session_id, _Session())
        st.generation += 1
        gen = st.generation
        st.pending.append(_Pending(generation=gen, input=text, message_id=message_id))
        st.last_push = time.monotonic()
        return gen


async def settle(session_id: str, my_gen: int) -> dict[str, Any]:
    """Return {kind: superseded|execute, ...} after quiet window."""
    deadline = time.monotonic() + HOLD_SECONDS + 0.05
    while True:
        with _lock:
            st = _sessions.get(session_id)
            last = st.last_push if st else 0.0
        now = time.monotonic()
        quiet_until = last + HOLD_SECONDS
        if now >= quiet_until or now >= deadline:
            break
        await asyncio.sleep(min(0.08, max(0.01, quiet_until - now)))

    with _lock:
        st = _sessions.get(session_id)
        if st is None or st.generation != my_gen:
            ids = []
            if st:
                ids = [p.message_id for p in st.pending if p.generation == my_gen and p.message_id]
            return {"kind": "superseded", "generation": my_gen, "message_ids": ids}

        pending = list(st.pending)
        st.pending.clear()
        ids = [p.message_id for p in pending if p.message_id]
        merged = "\n".join(p.input.strip() for p in pending if p.input.strip())
        return {
            "kind": "execute",
            "generation": my_gen,
            "merged_input": merged,
            "message_ids": ids,
        }


def clear(session_id: str) -> None:
    with _lock:
        _sessions.pop(session_id, None)
