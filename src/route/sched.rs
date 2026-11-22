use crate::{
    auth::TenantContext,
    route::AppState,
    sched::{cart::AbandonedCartScheduler, ndr::NdrScheduler, quiet::QuietHours},
};
use axum::{extract::State, response::IntoResponse, Json};
use chrono::{Local, Timelike};
use serde::Deserialize;
use serde_json::json;
use std::sync::Arc;

#[derive(Deserialize)]
pub struct CartRecoveryRequest {
    pub cart_id: String,
    pub customer_phone: String,
    pub cart_value_bdt: f64,
}

#[derive(Deserialize)]
pub struct CourierNdrRequest {
    pub tracking_code: String,
    pub customer_phone: String,
    pub ndr_reason: String,
}

pub async fn schedule_cart_recovery(
    State(_state): State<Arc<AppState>>,
    _tenant: TenantContext,
    Json(req): Json<CartRecoveryRequest>,
) -> impl IntoResponse {
    let result = AbandonedCartScheduler::schedule_recovery(
        &req.cart_id,
        &req.customer_phone,
        req.cart_value_bdt,
    );

    Json(json!({
        "success": true,
        "data": result
    }))
}

pub async fn schedule_courier_ndr(
    State(_state): State<Arc<AppState>>,
    _tenant: TenantContext,
    Json(req): Json<CourierNdrRequest>,
) -> impl IntoResponse {
    let result = NdrScheduler::schedule_courier_ndr_followup(
        &req.tracking_code,
        &req.customer_phone,
        &req.ndr_reason,
    );

    Json(json!({
        "success": true,
        "data": result
    }))
}

pub async fn get_quiet_hours_status() -> impl IntoResponse {
    let current_hour = Local::now().hour();
    let suppressed = QuietHours::should_suppress_outbound();

    Json(json!({
        "guardrail": "Marketing & Workflow Automation Quiet Hours",
        "quiet_period": "10:00 PM (22:00) - 08:00 AM (08:00)",
        "current_hour_local": current_hour,
        "outbound_suppressed": suppressed
    }))
}
