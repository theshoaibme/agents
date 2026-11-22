"""
3-Tier Returning-Customer Memory & Content-Click Anchor Store.

- Tier 1 (Hot): Last K turns per (tenant_id, channel, customer_id) in memory/Redis.
- Tier 2 (Warm): Persistent SQLite/PostgreSQL customer profiles, compact episode
  summaries, and O(1) `ref_id` content anchors for click-to-customize flows.
- Tier 3 (Cold): Ranked retrieval of top-3 relevant episode summaries when a
  returning customer (15-30+ days later) mentions an unlinked past topic.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "agent_memory.sqlite"


@dataclass
class ContentAnchor:
    tenant_id: str
    ref_id: str
    customer_id: Optional[str] = None
    product_id: Optional[str] = None
    title: str = ""
    variant: Dict[str, Any] = field(default_factory=dict)
    quoted_price: Optional[float] = None
    customization_state: Dict[str, Any] = field(default_factory=dict)
    updated_at: float = field(default_factory=time.time)


@dataclass
class CustomerMemoryProfile:
    tenant_id: str
    customer_id: str
    channel: str = "messenger"
    name: Optional[str] = None
    phone: Optional[str] = None
    area: Optional[str] = None
    lang: str = "mix"
    preferences: Dict[str, Any] = field(default_factory=dict)
    lost_sale_reasons: List[str] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)


@dataclass
class EpisodeSummary:
    episode_id: str
    tenant_id: str
    customer_id: str
    channel: str
    topic: str
    products: List[str]
    outcome: str
    summary_text: str
    created_at: float


class ThreeTierMemoryStore:
    """Thread-safe 3-tier memory store backed by in-memory Hot ring + SQLite Warm/Cold."""

    def __init__(self, db_path: Optional[Path] = None, hot_max_turns: int = 8):
        self.db_path = db_path or Path(os.getenv("AGENT_MEMORY_DB", str(DEFAULT_DB_PATH)))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.hot_max_turns = hot_max_turns
        self._lock = threading.Lock()
        self._hot: Dict[str, Deque[Dict[str, Any]]] = {}
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS customer_profiles (
                    tenant_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    channel TEXT NOT NULL DEFAULT 'messenger',
                    name TEXT,
                    phone TEXT,
                    area TEXT,
                    lang TEXT NOT NULL DEFAULT 'mix',
                    preferences_json TEXT NOT NULL DEFAULT '{}',
                    lost_sale_reasons_json TEXT NOT NULL DEFAULT '[]',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, customer_id)
                );

                CREATE TABLE IF NOT EXISTS conversation_episodes (
                    episode_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    customer_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    products_json TEXT NOT NULL DEFAULT '[]',
                    outcome TEXT NOT NULL DEFAULT 'open',
                    summary_text TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_episodes_cust
                    ON conversation_episodes (tenant_id, customer_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS content_anchors (
                    tenant_id TEXT NOT NULL,
                    ref_id TEXT NOT NULL,
                    customer_id TEXT,
                    product_id TEXT,
                    title TEXT NOT NULL DEFAULT '',
                    variant_json TEXT NOT NULL DEFAULT '{}',
                    quoted_price REAL,
                    customization_json TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (tenant_id, ref_id)
                );
                """
            )
            self._conn.commit()

    def _hot_key(self, tenant_id: str, channel: str, customer_id: str) -> str:
        return f"{tenant_id}:{channel}:{customer_id}"

    # --- Tier 1: Hot Working Memory ---

    def append_turn(
        self,
        tenant_id: str,
        customer_id: str,
        role: str,
        content: str,
        channel: str = "messenger",
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        key = self._hot_key(tenant_id, channel, customer_id)
        with self._lock:
            ring = self._hot.get(key)
            if ring is None:
                ring = deque(maxlen=self.hot_max_turns)
                self._hot[key] = ring
            ring.append({
                "role": role,
                "content": content,
                "ts": time.time(),
                "meta": meta or {},
            })

    def get_hot_turns(
        self,
        tenant_id: str,
        customer_id: str,
        channel: str = "messenger",
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        key = self._hot_key(tenant_id, channel, customer_id)
        with self._lock:
            turns = list(self._hot.get(key, ()))
        if limit is not None:
            return turns[-limit:]
        return turns

    # --- Tier 2: Warm Customer Profile & Content Anchors ---

    def upsert_profile(self, profile: CustomerMemoryProfile) -> CustomerMemoryProfile:
        profile.updated_at = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO customer_profiles (
                    tenant_id, customer_id, channel, name, phone, area, lang,
                    preferences_json, lost_sale_reasons_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, customer_id) DO UPDATE SET
                    channel = excluded.channel,
                    name = COALESCE(excluded.name, customer_profiles.name),
                    phone = COALESCE(excluded.phone, customer_profiles.phone),
                    area = COALESCE(excluded.area, customer_profiles.area),
                    lang = excluded.lang,
                    preferences_json = excluded.preferences_json,
                    lost_sale_reasons_json = excluded.lost_sale_reasons_json,
                    updated_at = excluded.updated_at
                """,
                (
                    profile.tenant_id,
                    profile.customer_id,
                    profile.channel,
                    profile.name,
                    profile.phone,
                    profile.area,
                    profile.lang,
                    json.dumps(profile.preferences),
                    json.dumps(profile.lost_sale_reasons),
                    profile.updated_at,
                ),
            )
            self._conn.commit()
        return profile

    def get_profile(self, tenant_id: str, customer_id: str) -> Optional[CustomerMemoryProfile]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM customer_profiles WHERE tenant_id = ? AND customer_id = ?",
                (tenant_id, customer_id),
            ).fetchone()
        if not row:
            return None
        return CustomerMemoryProfile(
            tenant_id=row["tenant_id"],
            customer_id=row["customer_id"],
            channel=row["channel"],
            name=row["name"],
            phone=row["phone"],
            area=row["area"],
            lang=row["lang"],
            preferences=json.loads(row["preferences_json"] or "{}"),
            lost_sale_reasons=json.loads(row["lost_sale_reasons_json"] or "[]"),
            updated_at=row["updated_at"],
        )

    def put_anchor(self, anchor: ContentAnchor) -> ContentAnchor:
        anchor.updated_at = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO content_anchors (
                    tenant_id, ref_id, customer_id, product_id, title,
                    variant_json, quoted_price, customization_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, ref_id) DO UPDATE SET
                    customer_id = COALESCE(excluded.customer_id, content_anchors.customer_id),
                    product_id = COALESCE(excluded.product_id, content_anchors.product_id),
                    title = excluded.title,
                    variant_json = excluded.variant_json,
                    quoted_price = COALESCE(excluded.quoted_price, content_anchors.quoted_price),
                    customization_json = excluded.customization_json,
                    updated_at = excluded.updated_at
                """,
                (
                    anchor.tenant_id,
                    anchor.ref_id,
                    anchor.customer_id,
                    anchor.product_id,
                    anchor.title,
                    json.dumps(anchor.variant),
                    anchor.quoted_price,
                    json.dumps(anchor.customization_state),
                    anchor.updated_at,
                ),
            )
            self._conn.commit()
        return anchor

    def get_anchor(self, tenant_id: str, ref_id: str) -> Optional[ContentAnchor]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM content_anchors WHERE tenant_id = ? AND ref_id = ?",
                (tenant_id, ref_id),
            ).fetchone()
        if not row:
            return None
        return ContentAnchor(
            tenant_id=row["tenant_id"],
            ref_id=row["ref_id"],
            customer_id=row["customer_id"],
            product_id=row["product_id"],
            title=row["title"],
            variant=json.loads(row["variant_json"] or "{}"),
            quoted_price=row["quoted_price"],
            customization_state=json.loads(row["customization_json"] or "{}"),
            updated_at=row["updated_at"],
        )

    # --- Tier 2/3: Episode Summaries & Ranked Cold Recall ---

    def save_episode(self, ep: EpisodeSummary) -> EpisodeSummary:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO conversation_episodes (
                    episode_id, tenant_id, customer_id, channel, topic,
                    products_json, outcome, summary_text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ep.episode_id,
                    ep.tenant_id,
                    ep.customer_id,
                    ep.channel,
                    ep.topic,
                    json.dumps(ep.products),
                    ep.outcome,
                    ep.summary_text,
                    ep.created_at,
                ),
            )
            self._conn.commit()
        return ep

    def search_episodes(
        self,
        tenant_id: str,
        customer_id: str,
        query: str = "",
        limit: int = 3,
    ) -> List[EpisodeSummary]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM conversation_episodes
                WHERE tenant_id = ? AND customer_id = ?
                ORDER BY created_at DESC LIMIT 30
                """,
                (tenant_id, customer_id),
            ).fetchall()

        episodes = [
            EpisodeSummary(
                episode_id=r["episode_id"],
                tenant_id=r["tenant_id"],
                customer_id=r["customer_id"],
                channel=r["channel"],
                topic=r["topic"],
                products=json.loads(r["products_json"] or "[]"),
                outcome=r["outcome"],
                summary_text=r["summary_text"],
                created_at=r["created_at"],
            )
            for r in rows
        ]
        if not query.strip():
            return episodes[:limit]

        q_tokens = set(re.findall(r"\w+", query.lower()))
        scored = []
        for idx, ep in enumerate(episodes):
            hay = f"{ep.topic} {' '.join(ep.products)} {ep.summary_text}".lower()
            h_tokens = set(re.findall(r"\w+", hay))
            overlap = len(q_tokens & h_tokens)
            # Recency tie-breaker
            scored.append((overlap, -idx, ep))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [item[2] for item in scored[:limit]]

    def build_lean_context(
        self,
        tenant_id: str,
        customer_id: str,
        query: str = "",
        channel: str = "messenger",
        ref_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Assembles a bounded (~300-500 tokens) memory payload for returning customers
        without loading or re-reading full historical chat logs.
        """
        anchor = self.get_anchor(tenant_id, ref_id) if ref_id else None
        profile = self.get_profile(tenant_id, customer_id)
        hot_turns = self.get_hot_turns(tenant_id, customer_id, channel=channel, limit=6)
        # Only search past episodes when hot memory is empty or query doesn't have an explicit ref_id
        episodes = [] if anchor else self.search_episodes(tenant_id, customer_id, query=query, limit=3)

        return {
            "memory_mode": "anchor_o1" if anchor else ("hot_plus_episodes" if episodes else "hot_only"),
            "anchor": asdict(anchor) if anchor else None,
            "customer_profile": asdict(profile) if profile else None,
            "recent_turns": hot_turns,
            "recalled_episodes": [
                {
                    "topic": ep.topic,
                    "products": ep.products,
                    "outcome": ep.outcome,
                    "summary": ep.summary_text[:280],
                }
                for ep in episodes
            ],
        }


_DEFAULT_STORE: Optional[ThreeTierMemoryStore] = None


def get_memory_store() -> ThreeTierMemoryStore:
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = ThreeTierMemoryStore()
    return _DEFAULT_STORE
