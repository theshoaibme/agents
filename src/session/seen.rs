//! Fire-and-forget "agent saw message" to Core internal API.

use serde_json::json;
use std::env;
use tracing::warn;

fn core_base() -> String {
    env::var("CORE_API_URL").unwrap_or_else(|_| "http://127.0.0.1:8003".to_string())
}

fn internal_token() -> String {
    env::var("INTERNAL_API_TOKEN")
        .or_else(|_| env::var("BMS_INTERNAL_TOKEN"))
        .or_else(|_| env::var("INTERNAL_SERVICE_TOKEN"))
        .unwrap_or_default()
}

/// Notify Core that the agent has seen these message ids (non-blocking best-effort).
pub async fn emit_seen(session_id: &str, message_ids: &[String], tenant_id: Option<&str>) {
    let ids: Vec<&String> = message_ids.iter().filter(|id| !id.is_empty()).collect();
    if ids.is_empty() || session_id.is_empty() {
        return;
    }

    let url = format!(
        "{}/api/internal/v1/portal/chat/seen",
        core_base().trim_end_matches('/')
    );
    let body = json!({
        "session_id": session_id,
        "message_ids": ids,
    });

    let client = match reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(3))
        .build()
    {
        Ok(c) => c,
        Err(e) => {
            warn!("seen client build failed: {e}");
            return;
        }
    };

    let mut req = client
        .post(&url)
        .header("Content-Type", "application/json")
        .header("Accept", "application/json");

    if let Some(t) = tenant_id {
        req = req.header("X-Tenant-ID", t);
    }
    let token = internal_token();
    if !token.is_empty() {
        req = req
            .header("X-Internal-Token", &token)
            .header("Authorization", format!("Bearer {token}"));
    }

    match req.json(&body).send().await {
        Ok(resp) if resp.status().is_success() => {}
        Ok(resp) => warn!("seen callback status={}", resp.status()),
        Err(e) => {
            // Twin Core (:8003) missing → connection refused. Dispatcher still marks seen
            // when the execute response returns; keep this best-effort and quiet-ish.
            let msg = e.to_string();
            if msg.contains("Connection refused") || msg.contains("error sending request") {
                warn!(
                    "seen callback unreachable at {url} — start Core twin (`make core` or artisan serve --port=8003). Sync seen still applies on turn response."
                );
            } else {
                warn!("seen callback failed: {e}");
            }
        }
    }
}
