"""
Persistent Session-Based Voice Calling Manager.

Supports both live audio WebSocket streams (PCM16/Opus -> STT -> Agent/Intent -> TTS)
and CallSim text turns, with pre-fetched customer/order memory, barge-in tracking,
and SQLite persistence.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CALL_DB = ROOT / "data" / "call_sessions.sqlite"


@dataclass
class CallSession:
    session_id: str
    tenant_id: str
    customer_id: str
    customer_phone: str
    profile_id: str = "cod_confirm"
    direction: str = "outbound"
    phase: str = "ringing"  # ringing | active | ended
    order_id: Optional[str] = None
    disposition: Optional[str] = None
    barge_in_active: bool = False
    prefetched_context: Dict[str, Any] = field(default_factory=dict)
    transcript: List[Dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


class CallSessionManager:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or Path(os.getenv("CALL_SESSION_DB", str(DEFAULT_CALL_DB)))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS call_sessions (
                    session_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    customer_phone TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    order_id TEXT,
                    disposition TEXT,
                    barge_in_active INTEGER NOT NULL DEFAULT 0,
                    prefetched_json TEXT NOT NULL DEFAULT '{}',
                    transcript_json TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            self._conn.commit()

    def start_session(
        self,
        tenant_id: str,
        customer_phone: str,
        customer_id: Optional[str] = None,
        profile_id: str = "cod_confirm",
        direction: str = "outbound",
        order_id: Optional[str] = None,
        prefetch: Optional[Dict[str, Any]] = None,
    ) -> CallSession:
        cid = customer_id or customer_phone
        # Pull lean customer memory so the voice agent knows past preferences/orders
        mem_ctx: Dict[str, Any] = {}
        try:
            from memory.tiers import get_memory_store

            mem_ctx = get_memory_store().build_lean_context(
                tenant_id=tenant_id, customer_id=cid, channel="voice"
            )
        except Exception:
            pass

        merged_prefetch = {**(prefetch or {}), "memory": mem_ctx}
        session = CallSession(
            session_id=f"cs_{uuid.uuid4().hex[:12]}",
            tenant_id=tenant_id,
            customer_id=cid,
            customer_phone=customer_phone,
            profile_id=profile_id,
            direction=direction,
            phase="active",
            order_id=order_id,
            prefetched_context=merged_prefetch,
        )
        self._save(session)
        return session

    def _save(self, s: CallSession) -> None:
        s.updated_at = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO call_sessions (
                    session_id, tenant_id, customer_id, customer_phone, profile_id,
                    direction, phase, order_id, disposition, barge_in_active,
                    prefetched_json, transcript_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    s.session_id,
                    s.tenant_id,
                    s.customer_id,
                    s.customer_phone,
                    s.profile_id,
                    s.direction,
                    s.phase,
                    s.order_id,
                    s.disposition,
                    1 if s.barge_in_active else 0,
                    json.dumps(s.prefetched_context),
                    json.dumps(s.transcript),
                    s.created_at,
                    s.updated_at,
                ),
            )
            self._conn.commit()

    def get_session(self, session_id: str) -> Optional[CallSession]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM call_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        return CallSession(
            session_id=row["session_id"],
            tenant_id=row["tenant_id"],
            customer_id=row["customer_id"],
            customer_phone=row["customer_phone"],
            profile_id=row["profile_id"],
            direction=row["direction"],
            phase=row["phase"],
            order_id=row["order_id"],
            disposition=row["disposition"],
            barge_in_active=bool(row["barge_in_active"]),
            prefetched_context=json.loads(row["prefetched_json"] or "{}"),
            transcript=json.loads(row["transcript_json"] or "[]"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def append_turn(
        self,
        session_id: str,
        role: str,
        text: str,
        barge_in: bool = False,
    ) -> Optional[CallSession]:
        s = self.get_session(session_id)
        if not s or s.phase == "ended":
            return s
        s.barge_in_active = barge_in
        s.transcript.append({"role": role, "text": text, "ts": time.time(), "barge_in": barge_in})
        self._save(s)
        return s

    def end_session(self, session_id: str, disposition: str = "completed") -> Optional[CallSession]:
        s = self.get_session(session_id)
        if not s:
            return None
        s.phase = "ended"
        s.disposition = disposition
        self._save(s)
        # Save compact call episode into 3-tier memory
        try:
            from memory.tiers import EpisodeSummary, get_memory_store

            summary = f"Voice call ({s.profile_id}, order={s.order_id or 'n/a'}) -> {disposition}. Turns: {len(s.transcript)}."
            get_memory_store().save_episode(
                EpisodeSummary(
                    episode_id=f"ep_{s.session_id}",
                    tenant_id=s.tenant_id,
                    customer_id=s.customer_id,
                    channel="voice",
                    topic=f"voice_{s.profile_id}",
                    products=[],
                    outcome=disposition,
                    summary_text=summary,
                    created_at=time.time(),
                )
            )
        except Exception:
            pass
        return s


_CALL_MGR: Optional[CallSessionManager] = None


def get_call_session_manager() -> CallSessionManager:
    global _CALL_MGR
    if _CALL_MGR is None:
        _CALL_MGR = CallSessionManager()
    return _CALL_MGR
