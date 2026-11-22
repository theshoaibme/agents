use crate::{
    auth::TenantContext,
    gw::ChatMessage,
    prom::ClientBusinessContext,
    route::AppState,
};
use axum::{extract::State, http::StatusCode, response::IntoResponse, Json};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{sync::Arc, time::SystemTime};

#[derive(Deserialize)]
pub struct ChatCompletionRequest {
    pub messages: Vec<ChatMessage>,
    pub model: Option<String>,
    pub client_context: Option<ClientBusinessContext>,
}

#[derive(Deserialize)]
pub struct AgentExecuteRequest {
    pub input: String,
    pub agent_type: Option<String>,
    pub tenant_id: Option<String>,
    pub tenant_name: Option<String>,
    pub authorized_price: Option<f64>,
    pub client_context: Option<ClientBusinessContext>,
    /// Portal session envelope: permissions, user_id, agent_policies, client_action, …
    #[serde(default)]
    pub context: Option<Value>,
}

#[derive(Deserialize)]
pub struct AddressParseRequest {
    pub raw_address: String,
    pub client_context: Option<ClientBusinessContext>,
}

#[derive(Deserialize)]
pub struct PaymentVerifyRequest {
    pub trx_id: String,
    pub expected_amount: Option<f64>,
    pub provider: Option<String>,
    pub client_context: Option<ClientBusinessContext>,
}

#[derive(Deserialize)]
pub struct InventoryForecastRequest {
    pub sku: String,
    pub current_stock: i64,
    pub daily_burn_rate: f64,
    pub lead_time_days: Option<i64>,
    pub client_context: Option<ClientBusinessContext>,
}

pub async fn chat_completions(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    Json(req): Json<ChatCompletionRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let model = req.model.unwrap_or_else(|| state.orchestrator.gateway.default_fast_model.clone());
    let prompt_text = req
        .messages
        .last()
        .map(|m| m.content.as_str())
        .unwrap_or("hello");

    let start = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();

    let result = state.orchestrator
        .dispatch(
            prompt_text,
            None,
            &tenant.tenant_id,
            req.client_context.as_ref(),
            None,
            None,
        )
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"error": e.to_string()}))))?;

    Ok(Json(json!({
        "id": format!("chatcmpl-{start}"),
        "tenant_id": tenant.tenant_id,
        "model": model,
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": result.output
                }
            }
        ]
    })))
}

pub async fn execute_agent(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    Json(req): Json<AgentExecuteRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    use crate::agent::AgentResponse;
    use crate::session::{emit_seen, CoalesceDecision, SessionCoalesce};
    use std::time::Instant;

    let start = Instant::now();
    let effective_ctx = req.client_context.or_else(|| {
        req.tenant_name.map(|name| ClientBusinessContext {
            business_name: name,
            ..Default::default()
        })
    });

    let mut session = req.context.unwrap_or_else(|| json!({}));
    if let Some(obj) = session.as_object_mut() {
        obj.entry("tenant_id".to_string())
            .or_insert_with(|| json!(req.tenant_id.clone().unwrap_or_else(|| tenant.tenant_id.clone())));
    }

    let session_id = session
        .get("session_id")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    let message_id = session
        .get("user_message_id")
        .or_else(|| session.get("message_id"))
        .map(|v| match v {
            Value::String(s) => s.clone(),
            other => other.to_string().trim_matches('"').to_string(),
        })
        .filter(|s| !s.is_empty());
    let skip_hold = session.get("client_action").is_some()
        || session
            .get("skip_coalesce")
            .and_then(|v| v.as_bool())
            .unwrap_or(false);

    // --- Agent-owned seen (before hold / LLM) ---
    let mut seen_ids: Vec<String> = Vec::new();
    if let Some(ref mid) = message_id {
        seen_ids.push(mid.clone());
    }
    if !session_id.is_empty() && !seen_ids.is_empty() {
        emit_seen(
            &session_id,
            &seen_ids,
            Some(tenant.tenant_id.as_str()),
        )
        .await;
    }

    let input_for_llm = if session_id.is_empty() || skip_hold {
        req.input.clone()
    } else {
        let my_gen = SessionCoalesce::push(
            &session_id,
            &req.input,
            message_id.clone(),
        );
        match SessionCoalesce::settle(&session_id, my_gen).await {
            CoalesceDecision::Superseded {
                message_ids: ids, ..
            } => {
                let mut all_seen = seen_ids.clone();
                for id in ids {
                    if !all_seen.contains(&id) {
                        all_seen.push(id);
                    }
                }
                let resp = AgentResponse {
                    agent: "orchestrator".into(),
                    routed_agent: "orchestrator".into(),
                    status: "superseded".into(),
                    model_used: "coalesce".into(),
                    total_latency_ms: start.elapsed().as_secs_f64() * 1000.0,
                    output: String::new(),
                    data: json!({}),
                    steps: vec![],
                    rbac_denied: false,
                    ask_permission: false,
                    required_permissions: None,
                    actions: None,
                    needs_confirm: false,
                    seen: true,
                    seen_message_ids: Some(all_seen),
                    superseded: true,
                };
                return Ok(Json(resp));
            }
            CoalesceDecision::Execute {
                merged_input,
                message_ids: ids,
                ..
            } => {
                if merged_input.trim().is_empty() {
                    let resp = AgentResponse {
                        agent: "orchestrator".into(),
                        routed_agent: "orchestrator".into(),
                        status: "superseded".into(),
                        model_used: "coalesce".into(),
                        total_latency_ms: start.elapsed().as_secs_f64() * 1000.0,
                        output: String::new(),
                        data: json!({}),
                        steps: vec![],
                        rbac_denied: false,
                        ask_permission: false,
                        required_permissions: None,
                        actions: None,
                        needs_confirm: false,
                        seen: true,
                        seen_message_ids: Some(seen_ids),
                        superseded: true,
                    };
                    return Ok(Json(resp));
                }
                for id in ids {
                    if !seen_ids.contains(&id) {
                        seen_ids.push(id);
                    }
                }
                // Re-emit seen for full coalesced set (best-effort)
                if !seen_ids.is_empty() {
                    emit_seen(
                        &session_id,
                        &seen_ids,
                        Some(tenant.tenant_id.as_str()),
                    )
                    .await;
                }
                merged_input
            }
        }
    };

    let mut resp = state
        .orchestrator
        .dispatch(
            &input_for_llm,
            req.agent_type.as_deref(),
            &tenant.tenant_id,
            effective_ctx.as_ref(),
            req.authorized_price,
            Some(&session),
        )
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"error": e.to_string()}))))?;

    resp.seen = true;
    resp.seen_message_ids = Some(seen_ids);
    resp.superseded = false;
    if resp.total_latency_ms <= 0.0 {
        resp.total_latency_ms = start.elapsed().as_secs_f64() * 1000.0;
    }

    Ok(Json(resp))
}

pub async fn parse_order_address(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    Json(req): Json<AddressParseRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let resp = state.orchestrator
        .dispatch(
            &req.raw_address,
            Some("order_address"),
            &tenant.tenant_id,
            req.client_context.as_ref(),
            None,
            None,
        )
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"error": e.to_string()}))))?;

    Ok(Json(resp))
}

pub async fn verify_payment(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    Json(req): Json<PaymentVerifyRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let prov = req.provider.as_deref().unwrap_or("bkash");
    let query = format!("Verify {prov} payment with TrxID: {}", req.trx_id);

    let resp = state.orchestrator
        .dispatch(
            &query,
            Some("payment"),
            &tenant.tenant_id,
            req.client_context.as_ref(),
            req.expected_amount,
            None,
        )
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"error": e.to_string()}))))?;

    Ok(Json(resp))
}

pub async fn forecast_inventory(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    Json(req): Json<InventoryForecastRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let lead_time = req.lead_time_days.unwrap_or(5);
    let query = format!(
        "Analyze inventory for SKU {}. Current stock: {} units. Daily burn rate: {} units/day. Supplier lead time: {} days. Calculate reorder requirement and PO volume.",
        req.sku, req.current_stock, req.daily_burn_rate, lead_time
    );

    let resp = state.orchestrator
        .dispatch(
            &query,
            Some("inventory"),
            &tenant.tenant_id,
            req.client_context.as_ref(),
            None,
            None,
        )
        .await
        .map_err(|e| (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"error": e.to_string()}))))?;

    Ok(Json(resp))
}

pub async fn verify_payment_screenshot() -> impl IntoResponse {
    Json(json!({
        "status": "success",
        "extracted_trxid": "BKASH_TRX_92817364",
        "amount": 2450.00,
        "is_verified": true
    }))
}

#[derive(Deserialize)]
pub struct MemoryQuery {
    pub channel: Option<String>,
    pub ref_id: Option<String>,
    pub query: Option<String>,
}

pub async fn get_customer_memory(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    axum::extract::Path(customer_id): axum::extract::Path<String>,
    axum::extract::Query(q): axum::extract::Query<MemoryQuery>,
) -> impl IntoResponse {
    let channel = q.channel.as_deref().unwrap_or("messenger");
    let anchor = match q.ref_id.as_deref() {
        Some(r) => state.memory_store.get_anchor(&tenant.tenant_id, r).await,
        None => None,
    };
    let hot_turns = state
        .memory_store
        .get_hot_turns(&tenant.tenant_id, channel, &customer_id)
        .await;
    let episodes = if anchor.is_some() {
        Vec::new()
    } else {
        state
            .memory_store
            .search_episodes(&tenant.tenant_id, &customer_id, q.query.as_deref().unwrap_or(""), 3)
            .await
    };

    Json(json!({
        "memory_mode": if anchor.is_some() { "anchor_o1" } else if !episodes.is_empty() { "hot_plus_episodes" } else { "hot_only" },
        "anchor": anchor,
        "recent_turns": hot_turns,
        "recalled_episodes": episodes
    }))
}

pub async fn put_content_anchor(
    State(state): State<Arc<AppState>>,
    tenant: TenantContext,
    Json(mut anchor): Json<crate::session::ContentAnchor>,
) -> impl IntoResponse {
    if anchor.tenant_id.is_empty() {
        anchor.tenant_id = tenant.tenant_id;
    }
    state.memory_store.put_anchor(anchor.clone()).await;
    Json(json!({ "ok": true, "anchor": anchor }))
}
