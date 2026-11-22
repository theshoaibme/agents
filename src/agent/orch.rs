use super::types::{AgentResponse, ExecutionStep};
use crate::{
    guard::{PriceGuard, SecurityGuard},
    gw::{AgentRouterGateway, ChatMessage},
    prom::{ClientBusinessContext, PromptManager},
    tool::{portal, ToolRegistry},
};
use anyhow::Result;
use serde_json::{json, Value};
use std::time::Instant;
use tracing::error;

#[derive(Clone)]
pub struct AgentOrchestrator {
    pub gateway: AgentRouterGateway,
    pub tools: ToolRegistry,
    pub prompt_manager: PromptManager,
}

impl AgentOrchestrator {
    pub fn new(gateway: AgentRouterGateway) -> Self {
        Self {
            gateway,
            tools: ToolRegistry::new(),
            prompt_manager: PromptManager::new("prompts"),
        }
    }

    pub fn get_model_for_agent(&self, agent_type: &str) -> &str {
        match agent_type {
            "triage" | "logistics" | "guardian" => &self.gateway.default_fast_model,
            "customer_support" | "sales" | "order_address" | "payment" | "orchestrator" => {
                &self.gateway.default_standard_model
            }
            "inventory" | "executive" => &self.gateway.default_reasoning_model,
            _ => &self.gateway.default_fast_model,
        }
    }

    /// Portal turns prefer fast/standard — avoid reasoning burn on CRUD/chat.
    pub fn get_model_for_agent_portal(&self, agent_type: &str) -> &str {
        match agent_type {
            "inventory" | "executive" => &self.gateway.default_standard_model,
            _ => self.get_model_for_agent(agent_type),
        }
    }

    pub fn get_system_prompt(&self, agent_type: &str, ctx: &ClientBusinessContext) -> String {
        let base = self.prompt_manager.render(agent_type, ctx);
        format!(
            "{base}\n\n## Portal\n\
             Use portal_crud for roles/clients/agents mutations. Never soft-refuse.\n\
             When the user already stated a goal (e.g. create client) and then sends name/email/phone, \
             call portal_crud immediately with that payload — do NOT ask \"what would you like me to do with these details?\".\n\
             Short replies. Actions only for real Yes/No chips. Never set confirmed yourself — UI or typed yes confirms."
        )
    }

    pub async fn route_task(&self, task_query: &str, ctx: &ClientBusinessContext) -> String {
        let router_prompt = self.prompt_manager.render("router", ctx);

        let messages = vec![ChatMessage {
            role: "user".to_string(),
            content: task_query.to_string(),
        }];

        match self
            .gateway
            .generate_json(
                &self.gateway.default_fast_model,
                &messages,
                Some(&router_prompt),
                Some(60),
            )
            .await
        {
            Ok(val) => {
                if let Some(agent) = val.get("agent").and_then(|a| a.as_str()) {
                    let clean = agent.trim().to_lowercase();
                    match clean.as_str() {
                        "orchestrator" | "customer_support" | "triage" | "sales" | "order_address"
                        | "logistics" | "payment" | "inventory" | "executive" | "guardian" => {
                            return clean
                        }
                        _ => {}
                    }
                }
            }
            Err(e) => {
                error!("Router classification fallback: {e}");
            }
        }

        "orchestrator".to_string()
    }

    fn empty_response(
        agent: &str,
        status: &str,
        model: &str,
        output: String,
        latency: f64,
        data: Value,
        steps: Vec<ExecutionStep>,
    ) -> AgentResponse {
        AgentResponse {
            agent: agent.to_string(),
            routed_agent: agent.to_string(),
            status: status.to_string(),
            model_used: model.to_string(),
            total_latency_ms: latency,
            output,
            data,
            steps,
            rbac_denied: false,
            ask_permission: false,
            required_permissions: None,
            actions: None,
            needs_confirm: false,
            seen: false,
            seen_message_ids: None,
            superseded: false,
        }
    }

    pub async fn dispatch(
        &self,
        user_input: &str,
        specified_agent: Option<&str>,
        tenant_id: &str,
        client_ctx: Option<&ClientBusinessContext>,
        authorized_price: Option<f64>,
        session_ctx: Option<&Value>,
    ) -> Result<AgentResponse> {
        let start_time = Instant::now();
        let default_ctx = ClientBusinessContext::default();
        let ctx = client_ctx.unwrap_or(&default_ctx);
        let mut session = session_ctx.cloned().unwrap_or_else(|| json!({}));
        let portal_turn = session.get("session_id").and_then(|v| v.as_str()).is_some()
            || session.get("user_id").is_some()
            || session.get("permissions").is_some();
        let max_steps: usize = if portal_turn { 2 } else { 3 };
        let session_id = session
            .get("session_id")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();

        // 1. Guardrail input validation (<2ms)
        let (is_safe, sanitized_input) = SecurityGuard::sanitize_input(user_input);
        if !is_safe {
            let blocked_msg = self.prompt_manager.render_guardrail_blocked(ctx);
            return Ok(Self::empty_response(
                "security_guardian",
                "flagged_by_guardrails",
                "guardrail_regex",
                blocked_msg,
                start_time.elapsed().as_secs_f64() * 1000.0,
                json!({}),
                vec![],
            ));
        }

        // 1b. Typed yes/ok against pending needs_confirm → portal_crud (no LLM stall)
        let already_has_client_action = session.get("client_action").is_some();
        if !session_id.is_empty()
            && !already_has_client_action
            && crate::session::is_affirmative(&sanitized_input)
        {
            if let Some(pending) = crate::session::take_pending_confirm(&session_id) {
                let client_action = crate::session::as_client_action(&pending);
                if let Some(obj) = session.as_object_mut() {
                    obj.insert("client_action".to_string(), client_action.clone());
                }
                let params = json!({
                    "resource": pending.resource,
                    "action": pending.action,
                    "id": pending.id,
                    "payload": pending.payload,
                    "tenant_id": tenant_id,
                    "user_id": session.get("user_id").cloned().unwrap_or(Value::Null),
                });
                let tool_res = portal::portal_crud(&params, &session).await;
                let latency = start_time.elapsed().as_secs_f64() * 1000.0;
                let mut resp = Self::empty_response(
                    "orchestrator",
                    if tool_res.get("ok").and_then(|v| v.as_bool()).unwrap_or(false) {
                        "success"
                    } else if tool_res
                        .get("ask_permission")
                        .and_then(|v| v.as_bool())
                        .unwrap_or(false)
                    {
                        "rbac_denied"
                    } else {
                        "success"
                    },
                    "pending_confirm",
                    tool_res
                        .get("message")
                        .or_else(|| tool_res.get("text"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("Done.")
                        .to_string(),
                    latency,
                    tool_res.clone(),
                    vec![ExecutionStep {
                        step: 1,
                        action: "portal_crud".to_string(),
                        parameters: Some(params),
                        result: Some(tool_res.clone()),
                        duration_ms: latency,
                    }],
                );
                resp.ask_permission = tool_res
                    .get("ask_permission")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                resp.rbac_denied = tool_res
                    .get("rbac_denied")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                resp.needs_confirm = tool_res
                    .get("needs_confirm")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                resp.actions = tool_res.get("actions").cloned();
                if resp.needs_confirm {
                    crate::session::put_pending_confirm(&session_id, &tool_res);
                }
                if let Some(Value::Array(arr)) = tool_res.get("required_permissions") {
                    resp.required_permissions = Some(
                        arr.iter()
                            .filter_map(|v| v.as_str().map(|s| s.to_string()))
                            .collect(),
                    );
                }
                return Ok(resp);
            }
        }

        // 1c. Create-client flow without LLM (works even when AgentRouter is 502)
        if portal_turn
            && !already_has_client_action
            && crate::session::create_client_intent(&session, &sanitized_input)
        {
            let reply_lang = session
                .get("reply_lang")
                .and_then(|v| v.as_str())
                .unwrap_or("en");
            if let Some(payload) = crate::session::extract_client_slots(&sanitized_input) {
                let params = json!({
                    "resource": "clients",
                    "action": "create",
                    "payload": payload,
                    "tenant_id": tenant_id,
                    "user_id": session.get("user_id").cloned().unwrap_or(Value::Null),
                });
                let tool_res = portal::portal_crud(&params, &session).await;
                let latency = start_time.elapsed().as_secs_f64() * 1000.0;
                let mut resp = Self::empty_response(
                    "orchestrator",
                    if tool_res
                        .get("ask_permission")
                        .and_then(|v| v.as_bool())
                        .unwrap_or(false)
                    {
                        "rbac_denied"
                    } else {
                        "success"
                    },
                    "slot_fill",
                    tool_res
                        .get("message")
                        .or_else(|| tool_res.get("text"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("Confirm create client?")
                        .to_string(),
                    latency,
                    tool_res.clone(),
                    vec![ExecutionStep {
                        step: 1,
                        action: "portal_crud".to_string(),
                        parameters: Some(params),
                        result: Some(tool_res.clone()),
                        duration_ms: latency,
                    }],
                );
                resp.ask_permission = tool_res
                    .get("ask_permission")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                resp.rbac_denied = tool_res
                    .get("rbac_denied")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                resp.needs_confirm = tool_res
                    .get("needs_confirm")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                resp.actions = tool_res.get("actions").cloned();
                if resp.needs_confirm && !session_id.is_empty() {
                    crate::session::put_pending_confirm(&session_id, &tool_res);
                }
                if tool_res.get("ok").and_then(|v| v.as_bool()).unwrap_or(false)
                    && !session_id.is_empty()
                {
                    crate::session::clear_pending_confirm(&session_id);
                }
                if let Some(Value::Array(arr)) = tool_res.get("required_permissions") {
                    resp.required_permissions = Some(
                        arr.iter()
                            .filter_map(|v| v.as_str().map(|s| s.to_string()))
                            .collect(),
                    );
                }
                return Ok(resp);
            }
            // Intent only — ask for slots without calling AgentRouter
            let latency = start_time.elapsed().as_secs_f64() * 1000.0;
            return Ok(Self::empty_response(
                "orchestrator",
                "success",
                "slot_fill_ask",
                crate::session::ask_for_client_slots_message(reply_lang),
                latency,
                json!({}),
                vec![],
            ));
        }

        // 2. Resolve target agent & model (fast-path local hint before router LLM)
        let fast_decision = super::fast_path::evaluate_fast_path(&sanitized_input);
        let target_agent = match specified_agent {
            Some(a) if !a.trim().is_empty() => a.trim().to_lowercase(),
            _ if portal_turn => "orchestrator".to_string(),
            _ => match fast_decision.hinted_agent.clone() {
                Some(hinted) => hinted,
                None => self.route_task(&sanitized_input, ctx).await,
            },
        };

        let explicit_model = session
            .get("model")
            .and_then(|v| v.as_str())
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty());

        let model_name = if let Some(m) = explicit_model {
            m
        } else if portal_turn {
            self.get_model_for_agent_portal(&target_agent).to_string()
        } else if fast_decision.is_fast {
            self.gateway.default_fast_model.clone()
        } else {
            self.get_model_for_agent(&target_agent).to_string()
        };
        let mut system_prompt = self.get_system_prompt(&target_agent, ctx);
        if portal_turn {
            system_prompt.push_str(
                "\nAnswer combined multi-line asks once. Do not invent multiple replies.",
            );
        }
        let tool_schemas = self.tools.get_schemas();
        let tool_instructions = self.prompt_manager.render_tool_instruction(&tool_schemas);
        let system_with_tools = format!("{system_prompt}\n\n{tool_instructions}");

        // Inject recent_chat so short follow-ups (yes / name+email) keep context
        let recent = crate::session::format_recent_chat(&session);
        let user_content = if recent.is_empty() {
            sanitized_input.clone()
        } else {
            format!("{recent}\n\n{sanitized_input}")
        };
        let mut messages = vec![ChatMessage {
            role: "user".to_string(),
            content: user_content,
        }];

        let mut execution_steps = Vec::new();
        let mut final_answer = String::new();
        let mut structured_data = json!({});
        let mut ask_permission = false;
        let mut rbac_denied = false;
        let mut needs_confirm = false;
        let mut required_permissions: Option<Vec<String>> = None;
        let mut actions: Option<Value> = None;

        // 3. ReAct loop (portal: 2 steps for speed)
        for step_idx in 0..max_steps {
            let step_start = Instant::now();
            let plan_res = self
                .gateway
                .generate_json(
                    &model_name,
                    &messages,
                    Some(&system_with_tools),
                    Some(2048),
                )
                .await;

            let plan = match plan_res {
                Ok(val) => val,
                Err(e) => {
                    let text = self
                        .gateway
                        .generate_message(
                            &model_name,
                            &messages,
                            Some(&system_prompt),
                            Some(1500),
                            None,
                        )
                        .await
                        .unwrap_or_default();
                    final_answer = text.trim().to_string();
                    if final_answer.is_empty() {
                        let msg = e.to_string();
                        final_answer = if msg.contains("502") || msg.contains("Bad Gateway") {
                            "The AI upstream (AgentRouter) is temporarily unavailable (502). Create-client and Yes/No confirms still work without the LLM — try again in a moment for other questions.".to_string()
                        } else {
                            "I could not reach the AI model right now. Please try again in a moment.".to_string()
                        };
                    }
                    break;
                }
            };

            let action = plan
                .get("action")
                .and_then(|a| a.as_str())
                .unwrap_or("concluded");
            let step_dur = step_start.elapsed().as_secs_f64() * 1000.0;

            if action == "final_answer" {
                final_answer = plan
                    .get("content")
                    .and_then(|c| c.as_str())
                    .unwrap_or("")
                    .to_string();
                structured_data = plan.get("data").cloned().unwrap_or(json!({}));
                execution_steps.push(ExecutionStep {
                    step: step_idx + 1,
                    action: "final_answer".to_string(),
                    parameters: None,
                    result: None,
                    duration_ms: step_dur,
                });
                break;
            } else if self.tools.has_tool(action)
                || tool_schemas.iter().any(|s| s.starts_with(action))
            {
                let mut params = plan.get("parameters").cloned().unwrap_or(json!({}));
                if params.get("tenant_id").is_none() {
                    params["tenant_id"] = json!(tenant_id);
                }
                if let Some(uid) = session.get("user_id") {
                    if params.get("user_id").is_none() {
                        params["user_id"] = uid.clone();
                    }
                }

                let tool_res = if action == "portal_crud" {
                    let res = portal::portal_crud(&params, &session).await;
                    // Chip or typed confirm succeeded — drop stash
                    if !session_id.is_empty()
                        && res.get("ok").and_then(|v| v.as_bool()).unwrap_or(false)
                    {
                        crate::session::clear_pending_confirm(&session_id);
                    }
                    res
                } else if action == "portal_capabilities" {
                    json!({
                        "ok": true,
                        "message": "Call portal_crud with resource+action; Core enforces Spatie.",
                        "resources": ["roles", "clients", "agents"]
                    })
                } else {
                    self.tools.execute(action, &params).unwrap_or_else(|e| {
                        json!({ "error": e.to_string(), "status": "failed" })
                    })
                };

                execution_steps.push(ExecutionStep {
                    step: step_idx + 1,
                    action: action.to_string(),
                    parameters: Some(params.clone()),
                    result: Some(tool_res.clone()),
                    duration_ms: step_dur,
                });

                // Surface ask_permission / needs_confirm immediately
                if tool_res
                    .get("ask_permission")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false)
                    || tool_res
                        .get("rbac_denied")
                        .and_then(|v| v.as_bool())
                        .unwrap_or(false)
                {
                    ask_permission = tool_res
                        .get("ask_permission")
                        .and_then(|v| v.as_bool())
                        .unwrap_or(true);
                    rbac_denied = true;
                    structured_data = tool_res.clone();
                    final_answer = tool_res
                        .get("text")
                        .or_else(|| tool_res.get("message"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_string();
                    if let Some(Value::Array(arr)) = tool_res.get("required_permissions") {
                        required_permissions = Some(
                            arr.iter()
                                .filter_map(|v| v.as_str().map(|s| s.to_string()))
                                .collect(),
                        );
                    }
                    actions = tool_res.get("actions").cloned();
                    break;
                }

                if tool_res
                    .get("needs_confirm")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false)
                {
                    needs_confirm = true;
                    structured_data = tool_res.clone();
                    final_answer = tool_res
                        .get("message")
                        .or_else(|| tool_res.get("text"))
                        .and_then(|v| v.as_str())
                        .unwrap_or("Please confirm.")
                        .to_string();
                    actions = tool_res.get("actions").cloned();
                    if !session_id.is_empty() {
                        crate::session::put_pending_confirm(&session_id, &tool_res);
                    }
                    break;
                }

                let asst_msg = self.prompt_manager.render_tool_turn_assistant(action, &params);
                let user_msg = self.prompt_manager.render_tool_turn_user(&tool_res);

                messages.push(ChatMessage {
                    role: "assistant".to_string(),
                    content: asst_msg,
                });
                messages.push(ChatMessage {
                    role: "user".to_string(),
                    content: user_msg,
                });
            } else {
                final_answer = plan
                    .get("content")
                    .and_then(|c| c.as_str())
                    .unwrap_or("")
                    .to_string();
                execution_steps.push(ExecutionStep {
                    step: step_idx + 1,
                    action: "concluded".to_string(),
                    parameters: None,
                    result: None,
                    duration_ms: step_dur,
                });
                break;
            }
        }

        // 4. Synthesis fallback if tools executed but answer was empty
        if final_answer.trim().is_empty() {
            if let Some(last_step) = execution_steps.iter().rev().find(|s| s.result.is_some()) {
                if let Some(ref res) = last_step.result {
                    structured_data = res.clone();
                    let synth_prompt = self.prompt_manager.render_synthesis(&system_prompt, res);
                    if let Ok(synth_text) = self
                        .gateway
                        .generate_message(
                            &model_name,
                            &[ChatMessage {
                                role: "user".to_string(),
                                content: sanitized_input.clone(),
                            }],
                            Some(&synth_prompt),
                            Some(1000),
                            None,
                        )
                        .await
                    {
                        final_answer = synth_text.trim().to_string();
                    }
                }
            }

            if final_answer.trim().is_empty() {
                final_answer = self.prompt_manager.render_error_recovery(ctx);
            }
        }

        // 5. Zero-hallucination price check
        if !PriceGuard::verify_price_consistency(&final_answer, authorized_price) {
            if let Some(price) = authorized_price {
                final_answer.push_str(&self.prompt_manager.render_price_note(price, &ctx.currency));
            }
        }

        let total_latency = start_time.elapsed().as_secs_f64() * 1000.0;
        let status = if rbac_denied {
            "rbac_denied"
        } else {
            "success"
        };

        Ok(AgentResponse {
            agent: target_agent.clone(),
            routed_agent: target_agent,
            status: status.to_string(),
            model_used: model_name,
            total_latency_ms: total_latency,
            output: final_answer,
            data: structured_data,
            steps: execution_steps,
            rbac_denied,
            ask_permission,
            required_permissions,
            actions,
            needs_confirm,
            seen: false,
            seen_message_ids: None,
            superseded: false,
        })
    }
}
