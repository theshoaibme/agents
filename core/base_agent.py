import time
from typing import Any, Dict, List, Optional
from client import llm_client
from config import settings
from core.guardrails import AgentGuardrails
from core.prompt_loader import prompt_manager
from runtime.agent_policy import policies_scope
from runtime.rbac_gate import permission_scope
from tools.registry import tool_registry


class BaseAgent:
    """
    Abstract Base Class for all BMS Autonomous Business Agents in Python.
    Executes tasks using the appropriate model tier from AgentRouter,
    enforces deterministic tool sandboxing, shared separated prompts, and defensive guardrails.
    """

    def __init__(
        self,
        name: str,
        role_description: str,
        model_name: Optional[str] = None,
        max_steps: int = 3,
        prompt_name: Optional[str] = None,
    ):
        self.name = name
        self.role_description = role_description
        self.model_name = model_name or settings.MODEL_FAST
        self.max_steps = max_steps
        self.prompt_name = prompt_name or name.replace("_agent", "")
        # Overridden per-execute when ctx sets portal_max_steps

    def build_system_prompt(self, context: Dict[str, Any]) -> str:
        """Existing role prompts preserved; append language + org scope notes only."""
        base = prompt_manager.render(self.prompt_name, context)
        ctx = context or {}
        lang = ctx.get("reply_lang") or (ctx.get("detected_lang") or {}).get("lang") or "match_user"
        enabled = ctx.get("enabled_agent_slugs") or (ctx.get("session_profile") or {}).get("enabled_agent_slugs") or []
        notes = [
            "",
            "## Runtime notes (additive)",
            f"- Reply language: match the user ({lang}). Bengali input → Bengali reply.",
            "- This organization only — no cross-tenant knowledge.",
            "- Prefer short chat-style replies (about 1–2 sentences) when possible.",
            "- You own the reply structure: respond as structured JSON when useful (you choose the fields).",
            "- Include actions/buttons only for real choices or yes/no confirms — never for chit-chat, lists, or Q&A; never invent OK/Thanks chips.",
            "- For portal mutations call portal_crud — never soft-refuse. Never set confirmed yourself; UI or typed yes confirms.",
            "- When the user already stated a goal (e.g. create client) and then sends name/email/phone, call portal_crud immediately — do NOT ask what to do with these details.",
            "- If ask_permission / required_permissions: name those Spatie perms. Never fake Approve.",
        ]
        if enabled:
            notes.append("- Enabled agent slugs: " + ", ".join(str(s) for s in enabled[:40]))
        return base + "\n".join(notes)

    async def execute(
        self,
        user_input: str,
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Executes the agent workflow against the user query and context.
        """
        start_time = time.time()
        ctx = context or {}
        tenant_id = ctx.get("tenant_id", "default_tenant")
        steps_limit = int(ctx.get("portal_max_steps") or self.max_steps)
        if steps_limit < 1:
            steps_limit = self.max_steps

        # 1. Guardrail input validation
        is_safe, sanitized_msg = AgentGuardrails.sanitize_input(user_input)
        if not is_safe:
            blocked_msg = prompt_manager.render("guardrail_blocked", ctx)
            return {
                "agent": self.name,
                "status": "flagged_by_guardrails",
                "output": blocked_msg,
                "latency_ms": round((time.time() - start_time) * 1000, 2),
                "model_used": "guardrail_regex",
                "steps": []
            }

        system_prompt = self.build_system_prompt(ctx)
        tool_schemas = tool_registry.get_schemas()

        # Load tool instruction from separated prompt
        tool_instructions = prompt_manager.load_template("tool_instruction").replace(
            "{{tool_schemas}}", str(list(tool_schemas.keys()))
        )
        system_with_tools = f"{system_prompt}\n\n{tool_instructions}"

        from runtime import pending_confirm as pend
        from runtime import slot_fill as slots

        session_id = str(ctx.get("session_id") or "")
        user_id = ctx.get("user_id")
        client_action = ctx.get("client_action")
        reply_lang = str(ctx.get("reply_lang") or "en")

        async def _portal_crud_direct(resource: str, action: str, payload: dict, client_action_override=None, id=None):
            tool_params = {
                "resource": resource,
                "action": action,
                "id": id,
                "payload": payload,
                "tenant_id": tenant_id,
                "_reply_lang": reply_lang,
                "_user_id": user_id,
                "_tenant_id": tenant_id,
                "_permissions": ctx.get("permissions"),
            }
            if isinstance(ctx.get("session_profile"), dict) and tool_params["_permissions"] is None:
                tool_params["_permissions"] = ctx["session_profile"].get("permissions")
            if client_action_override is not None:
                tool_params["_client_action"] = client_action_override
            tool_result = await tool_registry.execute("portal_crud", **tool_params)
            if isinstance(tool_result, dict) and tool_result.get("ok") and session_id:
                pend.clear(session_id)
            elif isinstance(tool_result, dict) and tool_result.get("needs_confirm") and session_id:
                pend.put(session_id, tool_result)
            latency = round((time.time() - start_time) * 1000, 2)
            out = {
                "agent": self.name,
                "status": "rbac_denied" if (isinstance(tool_result, dict) and tool_result.get("rbac_denied")) else "success",
                "output": str(
                    (tool_result or {}).get("message")
                    or (tool_result or {}).get("text")
                    or "Done."
                ),
                "latency_ms": latency,
                "model_used": "slot_fill" if client_action_override is None else "pending_confirm",
                "data": tool_result if isinstance(tool_result, dict) else {},
                "steps": [{
                    "step": 1,
                    "action": "portal_crud",
                    "parameters": {k: v for k, v in tool_params.items() if not str(k).startswith("_")},
                    "result": tool_result,
                    "duration_ms": latency,
                }],
            }
            if isinstance(tool_result, dict):
                if tool_result.get("ask_permission"):
                    out["ask_permission"] = True
                    out["required_permissions"] = tool_result.get("required_permissions") or []
                if tool_result.get("needs_confirm"):
                    out["needs_confirm"] = True
                if tool_result.get("actions") is not None:
                    out["actions"] = tool_result.get("actions")
                if tool_result.get("rbac_denied"):
                    out["rbac_denied"] = True
            return out

        # Typed yes against pending needs_confirm → portal_crud (no LLM stall)
        if session_id and client_action is None and pend.is_affirmative(sanitized_msg):
            pending = pend.take(session_id)
            if pending:
                return await _portal_crud_direct(
                    str(pending.get("resource")),
                    str(pending.get("action")),
                    pending.get("payload") or {},
                    client_action_override=pend.as_client_action(pending),
                    id=pending.get("id"),
                )

        # Create-client flow without LLM (works when AgentRouter is 502)
        if client_action is None and slots.create_client_intent(ctx, sanitized_msg):
            payload = slots.extract_client_slots(sanitized_msg)
            if payload:
                out = await _portal_crud_direct("clients", "create", payload)
                out["model_used"] = "slot_fill"
                return out
            return {
                "agent": self.name,
                "status": "success",
                "output": slots.ask_for_client_slots_message(reply_lang),
                "latency_ms": round((time.time() - start_time) * 1000, 2),
                "model_used": "slot_fill_ask",
                "data": {},
                "steps": [],
            }

        recent = pend.format_recent_chat(ctx)
        user_content = f"{recent}\n\n{sanitized_msg}" if recent else sanitized_msg
        messages = [{"role": "user", "content": user_content}]
        execution_steps = []
        final_answer = ""
        structured_data = {}

        # Portal turns pass Spatie effective permissions; gate tools to the messaging user
        perms = ctx.get("permissions")
        if perms is None and isinstance(ctx.get("session_profile"), dict):
            perms = ctx["session_profile"].get("permissions")
        agent_policies = ctx.get("agent_policies")
        if agent_policies is None and isinstance(ctx.get("session_profile"), dict):
            agent_policies = ctx["session_profile"].get("agent_policies")
        agent_slug = (
            ctx.get("agent_slug")
            or ctx.get("routed_agent")
            or self.name.replace("_agent", "")
            or self.name
        )

        with permission_scope(perms if isinstance(perms, (list, tuple, set)) else None):
            with policies_scope(
                agent_policies if isinstance(agent_policies, dict) else None,
                agent_slug=str(agent_slug) if agent_slug else None,
            ):
                # 2. ReAct reasoning loop
                for step_idx in range(steps_limit):
                    step_start = time.time()
                    try:
                        plan = await llm_client.generate_json(
                            model=self.model_name,
                            messages=messages,
                            system=system_with_tools,
                            max_tokens=2048
                        )
                    except Exception:
                        text_output = await llm_client.generate_message(
                            model=self.model_name,
                            messages=messages,
                            system=system_prompt,
                            max_tokens=1500
                        )
                        final_answer = text_output.strip()
                        break

                    action = plan.get("action")
                    step_duration = round((time.time() - step_start) * 1000, 2)

                    if action == "final_answer":
                        final_answer = plan.get("content", "")
                        structured_data = plan.get("data", {})
                        execution_steps.append({
                            "step": step_idx + 1,
                            "action": "final_answer",
                            "parameters": None,
                            "result": None,
                            "duration_ms": step_duration
                        })
                        break
                    elif action in tool_schemas:
                        tool_params = plan.get("parameters", {}) or {}
                        if "tenant_id" not in tool_params:
                            tool_params["tenant_id"] = tenant_id
                        tool_params["_reply_lang"] = reply_lang
                        if user_id is not None:
                            tool_params["_user_id"] = user_id
                        tool_params["_tenant_id"] = tenant_id
                        if client_action is not None:
                            tool_params["_client_action"] = client_action

                        tool_result = await tool_registry.execute(action, **tool_params)

                        # Surface RBAC / ask_permission / command deny as user-facing reply
                        if isinstance(tool_result, dict) and (
                            tool_result.get("rbac_denied")
                            or tool_result.get("ask_permission")
                            or tool_result.get("command_denied")
                        ):
                            final_answer = str(
                                tool_result.get("text")
                                or tool_result.get("message")
                                or tool_result.get("error")
                                or final_answer
                            )
                            structured_data = tool_result
                            execution_steps.append({
                                "step": step_idx + 1,
                                "action": action,
                                "parameters": {k: v for k, v in tool_params.items() if not str(k).startswith("_")},
                                "result": tool_result,
                                "duration_ms": step_duration,
                                "rbac_denied": True,
                            })
                            break

                        # Soft confirm chips for mutations the user already has rights for
                        if isinstance(tool_result, dict) and tool_result.get("needs_confirm"):
                            if session_id:
                                pend.put(session_id, tool_result)
                            final_answer = str(
                                tool_result.get("message")
                                or tool_result.get("text")
                                or final_answer
                            )
                            structured_data = tool_result
                            execution_steps.append({
                                "step": step_idx + 1,
                                "action": action,
                                "parameters": {k: v for k, v in tool_params.items() if not str(k).startswith("_")},
                                "result": tool_result,
                                "duration_ms": step_duration,
                            })
                            break

                        if (
                            session_id
                            and action == "portal_crud"
                            and isinstance(tool_result, dict)
                            and tool_result.get("ok")
                        ):
                            pend.clear(session_id)

                        execution_steps.append({
                            "step": step_idx + 1,
                            "action": action,
                            "parameters": {k: v for k, v in tool_params.items() if not str(k).startswith("_")},
                            "result": tool_result,
                            "duration_ms": step_duration
                        })

                        asst_turn = prompt_manager.load_template("tool_turn_assistant").replace(
                            "{{action}}", action
                        ).replace("{{parameters}}", str(tool_params))

                        user_turn = prompt_manager.load_template("tool_turn_user").replace(
                            "{{tool_result}}", str(tool_result)
                        )

                        messages.append({"role": "assistant", "content": asst_turn})
                        messages.append({"role": "user", "content": user_turn})
                    else:
                        final_answer = plan.get("content", "")
                        execution_steps.append({
                            "step": step_idx + 1,
                            "action": "concluded",
                            "parameters": None,
                            "result": None,
                            "duration_ms": step_duration
                        })
                        break

                # 3. Synthesis fallback if tools executed but answer is blank
                if not final_answer.strip():
                    last_tool_step = next((s for s in reversed(execution_steps) if s.get("result") is not None), None)
                    if last_tool_step:
                        structured_data = last_tool_step["result"]
                        synth_prompt = prompt_manager.load_template("synthesis").replace(
                            "{{system_prompt}}", system_prompt
                        ).replace("{{tool_result}}", str(structured_data))

                        synth_text = await llm_client.generate_message(
                            model=self.model_name,
                            messages=[{"role": "user", "content": sanitized_msg}],
                            system=synth_prompt,
                            max_tokens=1000
                        )
                        final_answer = synth_text.strip()

                    if not final_answer.strip():
                        final_answer = prompt_manager.render("error_recovery", ctx)

                # 4. Zero-hallucination price integrity check
                authorized_price = ctx.get("authorized_price")
                if not AgentGuardrails.verify_price_consistency(final_answer, authorized_price):
                    if authorized_price is not None:
                        currency = ctx.get("currency", "BDT")
                        price_note = prompt_manager.load_template("authorized_price_note").replace(
                            "{{authorized_price}}", str(authorized_price)
                        ).replace("{{currency}}", currency)
                        final_answer += price_note

        total_latency = round((time.time() - start_time) * 1000, 2)
        denied = any(s.get("rbac_denied") for s in execution_steps)
        ask = isinstance(structured_data, dict) and structured_data.get("ask_permission")

        out: Dict[str, Any] = {
            "agent": self.name,
            "status": "rbac_denied" if denied else "success",
            "rbac_denied": denied,
            "model_used": self.model_name,
            "latency_ms": total_latency,
            "output": final_answer,
            "data": structured_data,
            "steps": execution_steps
        }
        if ask:
            out["ask_permission"] = True
            out["required_permissions"] = structured_data.get("required_permissions") or []
            if structured_data.get("actions"):
                out["actions"] = structured_data["actions"]
        elif isinstance(structured_data, dict) and structured_data.get("needs_confirm"):
            out["needs_confirm"] = True
            if structured_data.get("actions"):
                out["actions"] = structured_data["actions"]
        return out
