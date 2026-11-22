pub mod ai;
pub mod call;
pub mod fb;
pub mod sched;
pub mod sys;

use crate::{agent::AgentOrchestrator, call::SharedSimStore, conf::AppConfig};
use axum::{
    routing::{get, post},
    Router,
};
use std::sync::Arc;

#[derive(Clone)]
pub struct AppState {
    pub config: Arc<AppConfig>,
    pub orchestrator: Arc<AgentOrchestrator>,
    pub sim_store: SharedSimStore,
    pub memory_store: crate::session::SessionMemoryStore,
}

pub fn create_router(state: Arc<AppState>) -> Router {
    Router::new()
        // System endpoints
        .route("/", get(sys::root))
        .route("/health", get(sys::health))
        .route("/v1/models", get(sys::get_models))
        .route("/api/ai/v1/models", get(sys::get_models))
        // AI & Multi-Agent endpoints (Standard & Legacy aliases for 100% backward compatibility)
        .route("/v1/chat/completions", post(ai::chat_completions))
        .route("/api/ai/v1/chat/completions", post(ai::chat_completions))
        .route("/api/v1/agents/execute", post(ai::execute_agent))
        .route("/api/ai/v1/agent/execute", post(ai::execute_agent))
        // Compatibility aliases used by the Laravel portal
        .route("/chat", post(ai::execute_agent))
        .route("/api/v1/orders/parse-address", post(ai::parse_order_address))
        .route("/api/ai/v1/agent/order-address", post(ai::parse_order_address))
        .route("/api/v1/payments/verify", post(ai::verify_payment))
        .route("/api/ai/v1/agent/payment-verify", post(ai::verify_payment))
        .route("/api/v1/payments/verify-screenshot", post(ai::verify_payment_screenshot))
        .route("/api/multimodal/v1/vision/verify-payment", post(ai::verify_payment_screenshot))
        .route("/api/v1/inventory/forecast", post(ai::forecast_inventory))
        .route("/api/ai/v1/agent/inventory-forecast", post(ai::forecast_inventory))
        // 3-Tier Memory & Content-Click Anchor endpoints
        .route("/api/ai/v1/memory/{customer_id}", get(ai::get_customer_memory))
        .route("/api/ai/v1/memory/anchor", post(ai::put_content_anchor))
        // Facebook Omnichannel Webhook endpoints
        .route(
            "/api/v1/webhooks/facebook",
            get(fb::fb_verify_webhook).post(fb::fb_handle_webhook),
        )
        // Telephony & Autonomous Calling endpoints
        .route("/api/telephony/v1/calls/dispatch", post(call::dispatch_call))
        .route("/api/telephony/v1/calls/logs", post(call::log_call))
        .route("/api/telephony/v1/calls/guardrails", get(call::get_call_guardrails))
        // Local dual-side CallSim (text-first, fast-path intents)
        .route("/api/telephony/v1/sim/start", post(call::sim_start))
        .route("/api/telephony/v1/sim/{id}/utter", post(call::sim_utter))
        .route("/api/telephony/v1/sim/{id}/hangup", post(call::sim_hangup))
        .route("/api/telephony/v1/sim/{id}", get(call::sim_get))
        .route("/api/telephony/v1/sim/{id}/stream", get(call::sim_ws))
        // Session-based live voice calling endpoints
        .route("/api/telephony/v1/calls/session", post(call::sim_start))
        .route("/api/telephony/v1/calls/session/{id}", get(call::sim_get))
        .route("/api/telephony/v1/calls/session/{id}/end", post(call::sim_hangup))
        .route("/api/telephony/v1/calls/{id}/stream", get(call::sim_ws))
        // Marketing & Workflow Automation Scheduling endpoints
        .route("/api/v1/sched/cart-recovery", post(sched::schedule_cart_recovery))
        .route("/api/v1/sched/courier-ndr", post(sched::schedule_courier_ndr))
        .route("/api/v1/sched/quiet-hours", get(sched::get_quiet_hours_status))
        .route("/sched/cart_recovery/trigger", post(sched::schedule_cart_recovery))
        .route("/sched/cart-recovery/trigger", post(sched::schedule_cart_recovery))
        .route("/sched/courier_ndr/trigger", post(sched::schedule_courier_ndr))
        .route("/sched/courier-ndr/trigger", post(sched::schedule_courier_ndr))
        // Attach unified state to all routes
        .with_state(state)
}
