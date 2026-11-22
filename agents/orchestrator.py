import logging
import time
from typing import Any, Dict, Optional
from client import llm_client
from config import settings
from agents.triage_agent import TriageAgent
from agents.sales_agent import SalesAgent
from agents.order_agent import OrderAddressAgent
from agents.logistics_agent import LogisticsAgent
from agents.payment_agent import PaymentAgent
from agents.inventory_agent import InventoryAgent
from agents.executive_agent import ExecutiveBriefingAgent
from agents.guardian_agent import GuardianAgent

from core.prompt_loader import prompt_manager

logger = logging.getLogger(__name__)


class AgentOrchestrator:
    """
    Central Supervisor & Dispatcher for the BMS Autonomous Agent Workforce.
    Routes queries to the specialized agent and coordinates supervisor workflows.
    """

    def __init__(self):
        self.agents = {
            "triage": TriageAgent(),
            "sales": SalesAgent(),
            "order_address": OrderAddressAgent(),
            "logistics": LogisticsAgent(),
            "payment": PaymentAgent(),
            "inventory": InventoryAgent(),
            "executive": ExecutiveBriefingAgent(),
            "guardian": GuardianAgent(),
        }

    async def route_task(
        self,
        task_query: str,
        context: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Uses fast model (gpt-5.6-sol) to classify customer or business message
        into the most appropriate specialized agent.
        """
        classification_prompt = prompt_manager.render("router", context)

        try:
            result = await llm_client.generate_json(
                model=settings.MODEL_FAST,
                messages=[{"role": "user", "content": task_query}],
                system=classification_prompt,
                max_tokens=60
            )
            detected = result.get("agent", "triage").lower().strip()
            if detected in self.agents:
                return detected
        except Exception as exc:
            logger.warning("Router classification fallback due to error: %s", exc)

        return "triage"

    async def dispatch(
        self,
        user_input: str,
        agent_type: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Dispatches a task to a specialized agent (auto-routing if not specified).
        Applies language detection + fast/deep path (dedicated free lightweight model on fast).
        """
        start_time = time.time()
        ctx = dict(context or {})
        working_input = user_input

        # PortalChatAgent session profile (templates, persona, voice, client packs)
        try:
            from runtime.session_profile import apply_session_profile

            snap = ctx.get("session_profile") or ctx.get("session_profile_snapshot")
            if snap:
                ctx = apply_session_profile(ctx, snap)
        except Exception as exc:
            logger.warning("session profile unavailable: %s", exc)

        # Agent-owned seen + coalesce (portal session_id)
        session_id = str(ctx.get("session_id") or "").strip()
        mid = ctx.get("user_message_id") or ctx.get("message_id")
        message_id = str(mid).strip() if mid is not None else ""
        skip_hold = bool(ctx.get("client_action") or ctx.get("skip_coalesce"))
        seen_ids: list[str] = [message_id] if message_id else []

        if session_id and seen_ids:
            try:
                from runtime.seen import emit_seen

                await emit_seen(session_id, seen_ids, tenant_id=str(ctx.get("tenant_id") or "") or None)
            except Exception as exc:
                logger.warning("seen emit failed: %s", exc)

        if session_id and not skip_hold:
            try:
                from runtime import coalesce as coal

                my_gen = coal.push(session_id, working_input, message_id or None)
                decision = await coal.settle(session_id, my_gen)
                if decision.get("kind") == "superseded":
                    ids = list(seen_ids)
                    for i in decision.get("message_ids") or []:
                        if i and i not in ids:
                            ids.append(str(i))
                    return {
                        "orchestrator_status": "superseded",
                        "routed_agent": agent_type or "orchestrator",
                        "total_latency_ms": round((time.time() - start_time) * 1000, 2),
                        "status": "superseded",
                        "superseded": True,
                        "seen": True,
                        "seen_message_ids": ids,
                        "output": "",
                        "reply": "",
                        "agent": agent_type or "orchestrator",
                        "model_used": "coalesce",
                        "steps": [],
                        "data": {},
                    }
                merged = str(decision.get("merged_input") or "").strip()
                if not merged:
                    return {
                        "orchestrator_status": "superseded",
                        "status": "superseded",
                        "superseded": True,
                        "seen": True,
                        "seen_message_ids": seen_ids,
                        "output": "",
                        "reply": "",
                        "agent": agent_type or "orchestrator",
                        "model_used": "coalesce",
                        "steps": [],
                        "total_latency_ms": round((time.time() - start_time) * 1000, 2),
                    }
                for i in decision.get("message_ids") or []:
                    if i and str(i) not in seen_ids:
                        seen_ids.append(str(i))
                working_input = merged
                try:
                    from runtime.seen import emit_seen

                    await emit_seen(session_id, seen_ids, tenant_id=str(ctx.get("tenant_id") or "") or None)
                except Exception:
                    pass
            except Exception as exc:
                logger.warning("coalesce failed: %s", exc)

        # Language detection (Banglish / bn / en) — honor language_policy when set
        try:
            from lang.detect import detect_language

            lang = detect_language(working_input)
            det = lang.to_dict()
            policy = (ctx.get("language_policy") or ctx.get("voice", {}).get("language_policy") or "match_user")
            if policy in ("bn", "en", "mix") and policy != "match_user":
                det["lang"] = policy
                det["policy_override"] = True
            if ctx.get("reply_lang") in ("bn", "en", "mix"):
                det = {**det, "lang": ctx["reply_lang"]}
            elif (ctx.get("session_profile") or {}).get("reply_lang") in ("bn", "en", "mix"):
                ctx["reply_lang"] = ctx["session_profile"]["reply_lang"]
                det = {**det, "lang": ctx["reply_lang"]}
            else:
                ctx["reply_lang"] = det.get("lang") or "en"
            ctx["detected_lang"] = det
        except Exception:
            ctx["detected_lang"] = {"lang": "mix", "confidence": 0.0}
            ctx.setdefault("reply_lang", "mix")

        # Agent-side slug gate (enabled_agent_slugs from Core Spatie+is_active+assignment)
        enabled = ctx.get("enabled_agent_slugs") or (ctx.get("session_profile") or {}).get("enabled_agent_slugs") or []
        if enabled and agent_type and agent_type not in ("orchestrator",) and agent_type not in enabled:
            reply_lang = ctx.get("reply_lang") or "en"
            deny = {
                "bn": "ভাই, আপনার এই এজেন্ট ব্যবহারের পারমিশন নাই।",
                "mix": "ভাই, এই agent use করার permission নাই।",
                "en": "Sorry — you do not have access to that agent.",
            }.get(reply_lang, "Sorry — you do not have access to that agent.")
            total_time = round((time.time() - start_time) * 1000, 2)
            return {
                "orchestrator_status": "rbac_denied",
                "routed_agent": "rbac_gate",
                "total_latency_ms": total_time,
                "detected_lang": ctx.get("detected_lang"),
                "rbac_denied": True,
                "ask_permission": True,
                "output": deny,
                "reply": deny,
                "agent": "rbac_gate",
                "status": "rbac_denied",
                "model_used": "rbac",
                "steps": [],
            }

        # Fast vs deep path — fast uses MODEL_FAST_FREE only
        try:
            from runtime.path_router import choose_path

            decision = choose_path(working_input)
            ctx["path_decision"] = {
                "path": decision.path,
                "model_ref": decision.model_ref,
                "model_id": decision.model_id,
                "max_tokens": decision.max_tokens,
                "reason": decision.reason,
                "allowed_tools": decision.allowed_tools,
            }
            ctx["preferred_model"] = decision.model_id
            ctx["max_tokens"] = decision.max_tokens
        except Exception as exc:
            logger.warning("path router unavailable: %s", exc)

        # Local weighted route hint (bridge agents: commerce/support/wma)
        try:
            from runtime.route_hint import route_hint as rh

            hint = rh(working_input)
            ctx["route_hint"] = hint.to_dict()
        except Exception as exc:
            logger.warning("route hint unavailable: %s", exc)

        # 1. Determine target agent (skip router LLM when agent_type set or portal session)
        target_agent_key = agent_type
        if not target_agent_key or target_agent_key not in self.agents:
            if session_id:
                target_agent_key = "orchestrator" if "orchestrator" in self.agents else next(iter(self.agents), "orchestrator")
            else:
                # Prefer local hint when it maps onto registered specialists; else LLM router
                hinted = (ctx.get("route_hint") or {}).get("route")
                bridge_map = {"commerce": "sales", "support": "triage", "wma": "triage"}
                if hinted in bridge_map and bridge_map[hinted] in self.agents:
                    target_agent_key = bridge_map[hinted]
                else:
                    target_agent_key = await self.route_task(working_input, ctx)

        # Per-agent required_permissions (messaging user's Spatie list)
        try:
            from runtime.agent_policy import check_invoke

            perms = ctx.get("permissions")
            if perms is None and isinstance(ctx.get("session_profile"), dict):
                perms = ctx["session_profile"].get("permissions")
            policies = ctx.get("agent_policies")
            if policies is None and isinstance(ctx.get("session_profile"), dict):
                policies = ctx["session_profile"].get("agent_policies")
            reply_lang = str(ctx.get("reply_lang") or "en")
            invoke_ok, ask = check_invoke(
                target_agent_key,
                perms if isinstance(perms, list) else None,
                policies if isinstance(policies, dict) else None,
                reply_lang=reply_lang,
            )
            if not invoke_ok and ask is not None:
                total_time = round((time.time() - start_time) * 1000, 2)
                text = str(ask.get("text") or ask.get("message") or "")
                return {
                    "orchestrator_status": "ask_permission",
                    "routed_agent": target_agent_key,
                    "total_latency_ms": total_time,
                    "detected_lang": ctx.get("detected_lang"),
                    "rbac_denied": True,
                    "ask_permission": True,
                    "required_permissions": ask.get("required_permissions") or [],
                    "actions": ask.get("actions") or [],
                    "output": text,
                    "reply": text,
                    "agent": target_agent_key,
                    "status": "rbac_denied",
                    "model_used": "agent_policy",
                    "data": ask,
                    "steps": [],
                }
        except Exception as exc:
            logger.warning("agent policy invoke check failed: %s", exc)

        agent = self.agents[target_agent_key]
        ctx["agent_slug"] = target_agent_key
        ctx["routed_agent"] = target_agent_key

        # Portal turns: faster ReAct
        if session_id:
            ctx["portal_max_steps"] = 2

        # Explicit model/provider override from API request
        if ctx.get("model"):
            ctx["preferred_model"] = str(ctx["model"])
        if ctx.get("provider"):
            ctx["preferred_provider"] = str(ctx["provider"])

        # 3-Tier Returning-Customer Memory & O(1) Content-Click Anchor
        tenant_id = str(ctx.get("tenant_id") or "default")
        customer_id = str(ctx.get("customer_id") or ctx.get("sender_id") or "").strip()
        channel = str(ctx.get("channel") or "messenger")
        ref_id = ctx.get("ref_id")
        if customer_id:
            try:
                from memory.tiers import get_memory_store

                mem_store = get_memory_store()
                ctx["memory_context"] = mem_store.build_lean_context(
                    tenant_id=tenant_id,
                    customer_id=customer_id,
                    query=working_input,
                    channel=channel,
                    ref_id=str(ref_id) if ref_id else None,
                )
            except Exception as exc:
                logger.warning("3-tier memory load failed: %s", exc)

        # 2. Execute selected agent
        agent_result = await agent.execute(working_input, ctx)

        # Persist turn into Tier-1 Hot Memory
        if customer_id:
            try:
                from memory.tiers import get_memory_store

                mem_store = get_memory_store()
                mem_store.append_turn(tenant_id, customer_id, "user", working_input, channel=channel)
                reply_text = str(agent_result.get("output") or agent_result.get("reply") or "")
                if reply_text:
                    mem_store.append_turn(tenant_id, customer_id, "assistant", reply_text, channel=channel)
            except Exception as exc:
                logger.warning("3-tier memory append failed: %s", exc)

        # 3. Add orchestration metadata
        total_time = round((time.time() - start_time) * 1000, 2)
        out = {
            "orchestrator_status": "completed",
            "routed_agent": target_agent_key,
            "total_latency_ms": total_time,
            "detected_lang": ctx.get("detected_lang"),
            "path_decision": ctx.get("path_decision"),
            "seen": True,
            "seen_message_ids": seen_ids,
            "superseded": False,
            **agent_result
        }
        out["seen"] = True
        out["seen_message_ids"] = seen_ids
        return out


# Global orchestrator instance
orchestrator = AgentOrchestrator()
