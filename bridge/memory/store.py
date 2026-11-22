"""
Centralized agent memory (LangGraph checkpointer + optional Mem0 + turn buffer).

All agents should use MemoryFacade / get_agent_memory — do not scatter checkpointers.
Graph performance: prefer sqlite/langgraph checkpoints; prune/summarize via optimize().
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from bridge.config_loader import BridgeConfig


def build_checkpointer(cfg: BridgeConfig):
    """LangGraph checkpoint memory (free, local). Mem0 optional when enabled."""
    provider = cfg.settings.get("memory", {}).get("provider", "langgraph")
    session = cfg.settings.get("session", {})
    mode = session.get("checkpointer", "memory")

    if provider == "mem0" and cfg.settings.get("memory", {}).get("mem0", {}).get("enabled"):
        try:
            from mem0 import Memory  # type: ignore

            return ("mem0", Memory())
        except Exception:
            pass

    try:
        from langgraph.checkpoint.memory import MemorySaver

        if mode == "sqlite":
            try:
                from langgraph.checkpoint.sqlite import SqliteSaver
                import sqlite3

                path = cfg.path(session.get("sqlite_path", "data/checkpoints.sqlite"))
                path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(path), check_same_thread=False)
                return ("langgraph-sqlite", SqliteSaver(conn))
            except Exception:
                return ("langgraph-memory", MemorySaver())
        return ("langgraph-memory", MemorySaver())
    except ImportError:
        return ("none", None)


@dataclass
class MemoryStats:
    turns: int = 0
    notes: int = 0
    pruned: int = 0
    provider: str = "none"


class MemoryFacade:
    """
    Central agent memory facade.
    - LangGraph checkpointer for graph state (performance path)
    - Short note buffer + turn ring for prompt context
    - optimize() prunes old turns per settings.memory.*
    """

    def __init__(self, cfg: BridgeConfig):
        self.cfg = cfg
        self.kind, self.backend = build_checkpointer(cfg)
        mem = cfg.settings.get("memory") or {}
        self.max_turns = int(mem.get("max_turns", 40))
        self.max_notes = int(mem.get("max_notes", 50))
        self.summarize_after = int(mem.get("summarize_after_turns", 24))
        self._notes: list[str] = []
        self._turns: list[dict[str, Any]] = []
        self._summary: str = ""
        self._stats = MemoryStats(provider=self.kind)

    def remember(self, text: str) -> None:
        self._notes.append(text)
        self._stats.notes = len(self._notes)
        self.optimize()

    def recall(self) -> list[str]:
        return list(self._notes)

    def add_turn(self, role: str, content: str, meta: Optional[dict] = None) -> None:
        self._turns.append({"role": role, "content": content, "meta": meta or {}})
        self._stats.turns = len(self._turns)
        self.optimize()

    def recent_turns(self, limit: int | None = None) -> list[dict[str, Any]]:
        n = limit or self.max_turns
        return list(self._turns[-n:])

    def summary(self) -> str:
        return self._summary

    def optimize(self) -> MemoryStats:
        """Central memory optimization: ring-buffer prune + light summary stitch."""
        pruned = 0
        if len(self._notes) > self.max_notes:
            drop = len(self._notes) - self.max_notes
            self._notes = self._notes[drop:]
            pruned += drop
        if len(self._turns) > self.max_turns:
            drop = len(self._turns) - self.max_turns
            overflow = self._turns[:drop]
            self._turns = self._turns[drop:]
            pruned += drop
            # Fold overflow into running summary (no LLM — deterministic stitch)
            blob = " | ".join(f"{t.get('role')}: {str(t.get('content', ''))[:80]}" for t in overflow[-5:])
            if blob:
                self._summary = (self._summary + " … " + blob).strip(" …")[-2000:]
        elif len(self._turns) >= self.summarize_after and not self._summary:
            early = self._turns[: min(5, len(self._turns))]
            self._summary = " | ".join(f"{t.get('role')}: {str(t.get('content', ''))[:60]}" for t in early)
        self._stats.pruned += pruned
        self._stats.notes = len(self._notes)
        self._stats.turns = len(self._turns)
        return self._stats

    def context_block(
        self,
        tenant_id: Optional[str] = None,
        customer_id: Optional[str] = None,
        channel: str = "messenger",
        ref_id: Optional[str] = None,
        query: str = "",
    ) -> dict[str, Any]:
        """Payload for agent ctx / graph nodes — keeps prompts lean."""
        if tenant_id and customer_id:
            try:
                from memory.tiers import get_memory_store

                return get_memory_store().build_lean_context(
                    tenant_id=tenant_id,
                    customer_id=customer_id,
                    query=query,
                    channel=channel,
                    ref_id=ref_id,
                )
            except Exception:
                pass
        self.optimize()
        return {
            "memory_provider": self.kind,
            "summary": self._summary,
            "notes": self.recall()[-10:],
            "recent_turns": self.recent_turns(12),
            "stats": {
                "turns": self._stats.turns,
                "notes": self._stats.notes,
                "pruned": self._stats.pruned,
            },
        }

    def as_langgraph(self) -> Any:
        if self.kind.startswith("langgraph"):
            return self.backend
        return None


_GLOBAL: MemoryFacade | None = None


def get_agent_memory(cfg: BridgeConfig | None = None) -> MemoryFacade:
    """Singleton access point for centralized agent memory."""
    global _GLOBAL
    if _GLOBAL is None:
        if cfg is None:
            from bridge.config_loader import load_bridge_config

            cfg = load_bridge_config()
        _GLOBAL = MemoryFacade(cfg)
    return _GLOBAL


def reset_agent_memory() -> None:
    global _GLOBAL
    _GLOBAL = None
