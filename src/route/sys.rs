use crate::route::AppState;
use axum::{extract::State, response::IntoResponse, Json};
use serde_json::json;
use std::{sync::Arc, time::SystemTime};

pub async fn root() -> impl IntoResponse {
    let now = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs_f64();

    Json(json!({
        "service": "BMS Dedicated AI & High-Performance Rust Agent Server",
        "status": "online",
        "version": "2.0.0",
        "timestamp": now
    }))
}

pub async fn health(State(state): State<Arc<AppState>>) -> impl IntoResponse {
    Json(json!({
        "status": "healthy",
        "gateway": "agentrouter.org",
        "runtime": "Rust / Tokio / Axum",
        "active_models": {
            "tier_1_fast": state.config.model_fast,
            "tier_2_standard": state.config.model_standard,
            "tier_3_reasoning": state.config.model_reasoning
        },
        "registered_agents": [
            "triage", "sales", "order_address", "logistics",
            "payment", "inventory", "executive", "guardian"
        ],
        "active_modules": [
            "facebook_omnichannel_messaging",
            "autonomous_telephony_calling",
            "workflow_automations_scheduling",
            "deterministic_guardrails"
        ]
    }))
}

pub async fn get_models(State(state): State<Arc<AppState>>) -> impl IntoResponse {
    Json(json!({
        "models": [
            {
                "id": state.config.model_fast,
                "tier": "Tier 1: High-Speed Triage & Logistics",
                "recommended_for": ["Triage", "Logistics Tracking", "Safety Guardian"]
            },
            {
                "id": state.config.model_standard,
                "tier": "Tier 2: Structured Execution & Extraction",
                "recommended_for": ["Consultative Sales", "Address Parsing", "Payment Verification"]
            },
            {
                "id": state.config.model_reasoning,
                "tier": "Tier 3: Deep Analytical Reasoning",
                "recommended_for": ["Inventory Forecasting", "Executive Morning Briefings"]
            }
        ]
    }))
}
