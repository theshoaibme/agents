use crate::{
    auth::TenantContext,
    call::{
        disp::{CallDispatcher, CallDispatchRequest},
        guard::TelephonyGuard,
        log::CallLogger,
        sim::{SimStartRequest, SimUtterRequest},
    },
    route::AppState,
};
use axum::{
    extract::{
        ws::{Message, WebSocket, WebSocketUpgrade},
        Path, State,
    },
    http::StatusCode,
    response::IntoResponse,
    Json,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::sync::Arc;

#[derive(Deserialize)]
pub struct LogCallRequest {
    pub call_id: String,
    pub customer_phone: String,
    pub duration_seconds: u32,
    pub disposition: String,
    pub transcript: Option<Vec<Value>>,
    pub direction: Option<String>,
}

#[derive(Deserialize)]
pub struct HangupRequest {
    pub disposition: Option<String>,
}

pub async fn dispatch_call(
    State(_state): State<Arc<AppState>>,
    _tenant: TenantContext,
    Json(req): Json<CallDispatchRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let dnc_list = &["+8801700000000", "+8801800000000", "01700000000"];
    let merchant_name = req.tenant_id.as_deref().unwrap_or("BMS Merchant");

    match CallDispatcher::dispatch(&req, dnc_list, merchant_name) {
        Ok(result) => Ok(Json(json!({
            "success": true,
            "data": result
        }))),
        Err(err) => Err((
            StatusCode::BAD_REQUEST,
            Json(json!({
                "success": false,
                "error": err
            })),
        )),
    }
}

pub async fn log_call(
    State(_state): State<Arc<AppState>>,
    _tenant: TenantContext,
    Json(req): Json<LogCallRequest>,
) -> impl IntoResponse {
    let transcript = req.transcript.unwrap_or_default();
    let direction = req.direction.as_deref().unwrap_or("outbound");
    let record = CallLogger::create_record_with_direction(
        &req.call_id,
        &req.customer_phone,
        req.duration_seconds,
        &req.disposition,
        transcript,
        direction,
    );

    Json(json!({
        "success": true,
        "message": "Call log recorded successfully",
        "data": record
    }))
}

pub async fn get_call_guardrails() -> impl IntoResponse {
    let now_allowed = TelephonyGuard::is_current_time_allowed();
    Json(json!({
        "guardrail": "Autonomous Telephony Calling Window",
        "calling_window": "09:00 AM - 08:30 PM (BDT Local)",
        "currently_allowed": now_allowed,
        "dnc_protection": "Active",
        "sim_bypass_window": "Use sim_bypass_window=true on /sim/start for local overnight tests",
        "supported_personas": ["Professional", "Friendly", "Casual", "VIP"],
        "call_profiles": ["cod_confirm", "order_followup", "inbound_support", "sales_outbound"]
    }))
}

pub async fn sim_start(
    State(state): State<Arc<AppState>>,
    Json(req): Json<SimStartRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let mut store = state.sim_store.write().await;
    match store.start(req) {
        Ok(session) => Ok(Json(json!({
            "success": true,
            "sim_id": session.id,
            "phase": session.phase,
            "profile_id": session.profile_id,
            "opening": session.transcript.first().map(|t| &t.text),
            "context": {
                "order_id": session.context.order_id,
                "amount": session.context.amount,
                "currency": session.context.currency,
                "address": session.context.address,
                "customer_name": session.context.customer_name,
                "delivery_fee": session.context.delivery_fee,
                "merchant_name": session.context.merchant_name,
            }
        }))),
        Err(err) => Err((
            StatusCode::BAD_REQUEST,
            Json(json!({ "success": false, "error": err })),
        )),
    }
}

pub async fn sim_utter(
    State(state): State<Arc<AppState>>,
    Path(sim_id): Path<String>,
    Json(req): Json<SimUtterRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let mut store = state.sim_store.write().await;
    match store.utter(&sim_id, req) {
        Ok(turn) => Ok(Json(json!({
            "success": true,
            "data": turn
        }))),
        Err(err) => Err((
            StatusCode::BAD_REQUEST,
            Json(json!({ "success": false, "error": err })),
        )),
    }
}

pub async fn sim_hangup(
    State(state): State<Arc<AppState>>,
    Path(sim_id): Path<String>,
    Json(req): Json<HangupRequest>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let mut store = state.sim_store.write().await;
    match store.hangup(&sim_id, req.disposition) {
        Ok(record) => Ok(Json(json!({
            "success": true,
            "data": record
        }))),
        Err(err) => Err((
            StatusCode::BAD_REQUEST,
            Json(json!({ "success": false, "error": err })),
        )),
    }
}

pub async fn sim_get(
    State(state): State<Arc<AppState>>,
    Path(sim_id): Path<String>,
) -> Result<impl IntoResponse, (StatusCode, Json<Value>)> {
    let store = state.sim_store.read().await;
    match store.get(&sim_id) {
        Some(session) => Ok(Json(json!({
            "success": true,
            "sim_id": session.id,
            "phase": session.phase,
            "disposition": session.disposition,
            "turn_count": session.turn_count,
            "transcript": session.transcript,
            "context": session.context,
        }))),
        None => Err((
            StatusCode::NOT_FOUND,
            Json(json!({ "success": false, "error": "sim not found" })),
        )),
    }
}

pub async fn sim_ws(
    ws: WebSocketUpgrade,
    State(state): State<Arc<AppState>>,
    Path(sim_id): Path<String>,
) -> impl IntoResponse {
    ws.on_upgrade(move |socket| handle_sim_socket(socket, state, sim_id))
}

async fn handle_sim_socket(mut socket: WebSocket, state: Arc<AppState>, sim_id: String) {
    {
        let store = state.sim_store.read().await;
        if store.get(&sim_id).is_none() {
            let _ = socket
                .send(Message::Text(
                    json!({"error": "sim not found"}).to_string().into(),
                ))
                .await;
            return;
        }
    }

    let _ = socket
        .send(Message::Text(
            json!({"ok": true, "sim_id": sim_id, "hint": "send JSON {\"text\":\"...\"}"})
                .to_string()
                .into(),
        ))
        .await;

    while let Some(Ok(msg)) = socket.recv().await {
        let text = match msg {
            Message::Text(t) => t.to_string(),
            Message::Close(_) => break,
            _ => continue,
        };

        let utter: SimUtterRequest = match serde_json::from_str(&text) {
            Ok(u) => u,
            Err(_) => SimUtterRequest {
                seat: Some("b".into()),
                text,
                offline_edge: Some(true),
                edge_reply: None,
            },
        };

        let result = {
            let mut store = state.sim_store.write().await;
            store.utter(&sim_id, utter)
        };

        let payload = match result {
            Ok(turn) => json!({"success": true, "data": turn}),
            Err(e) => json!({"success": false, "error": e}),
        };
        if socket
            .send(Message::Text(payload.to_string().into()))
            .await
            .is_err()
        {
            break;
        }
    }
}
