use crate::{
    fb::{FacebookEventPayload, FacebookMessenger, FacebookSignature, FacebookWebhook, WebhookVerificationQuery},
    route::AppState,
};
use axum::{
    body::Bytes,
    extract::{Query, State},
    http::{HeaderMap, StatusCode},
    response::IntoResponse,
    Json,
};
use serde_json::json;
use std::sync::Arc;
use tracing::{info, warn};

pub async fn fb_verify_webhook(
    State(state): State<Arc<AppState>>,
    Query(query): Query<WebhookVerificationQuery>,
) -> Result<String, StatusCode> {
    if let Some(challenge) = FacebookWebhook::verify_challenge(&query, &state.config.fb_verify_token) {
        info!("Facebook webhook challenge successfully verified!");
        Ok(challenge)
    } else {
        warn!("Facebook webhook verification failed: Invalid verify token or mode");
        Err(StatusCode::FORBIDDEN)
    }
}

pub async fn fb_handle_webhook(
    State(state): State<Arc<AppState>>,
    headers: HeaderMap,
    body: Bytes,
) -> Result<impl IntoResponse, StatusCode> {
    // 1. Validate signature if provided
    if let Some(sig_header) = headers.get("X-Hub-Signature-256").and_then(|h| h.to_str().ok()) {
        if !FacebookSignature::verify(&body, sig_header, &state.config.fb_app_secret) {
            warn!("Facebook webhook signature mismatch!");
            return Err(StatusCode::FORBIDDEN);
        }
    }

    // 2. Parse event payload
    let Ok(payload) = serde_json::from_slice::<FacebookEventPayload>(&body) else {
        return Ok(Json(json!({ "status": "ignored", "reason": "non_json_payload" })));
    };

    let messages = FacebookWebhook::extract_messages(&payload);
    let mut replies = Vec::new();

    for (sender_id, text) in messages {
        info!("Received Facebook Messenger message from {sender_id}: {text}");

        // Dispatch message through Autonomous Agent Orchestrator
        if let Ok(agent_resp) = state
            .orchestrator
            .dispatch(&text, None, "fb_tenant", None, None, None)
            .await
        {
            let reply_payload = FacebookMessenger::build_send_payload(&sender_id, &agent_resp.output);
            replies.push(reply_payload);
        }
    }

    Ok(Json(json!({
        "status": "received",
        "processed_messages_count": replies.len(),
        "mock_replies": replies
    })))
}
