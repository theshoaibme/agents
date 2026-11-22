//! Local Anthropic-compatible AI relay (:8004).
//! Agent posts here; relay loads upstream credentials from Core Model Config.

use axum::{
    body::Bytes,
    extract::State,
    http::{HeaderMap, StatusCode},
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use serde_json::{json, Value};
use std::sync::Arc;
use std::time::{Duration, Instant};
use tokio::sync::RwLock;
use tracing::{info, warn};

#[derive(Clone)]
pub struct RelayState {
    pub core_api_url: String,
    pub internal_token: String,
    pub fallback_upstream_base: String,
    pub fallback_upstream_key: String,
    pub http: reqwest::Client,
    cache: Arc<RwLock<Option<CachedRelayConfig>>>,
}

#[derive(Clone)]
struct CachedRelayConfig {
    fetched_at: Instant,
    upstream_base: String,
    api_key: String,
    timeout_secs: u64,
}

const CACHE_TTL: Duration = Duration::from_secs(30);

impl RelayState {
    pub fn new(
        core_api_url: String,
        internal_token: String,
        fallback_upstream_base: String,
        fallback_upstream_key: String,
    ) -> anyhow::Result<Self> {
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(90))
            .pool_max_idle_per_host(10)
            .build()?;

        Ok(Self {
            core_api_url: core_api_url.trim_end_matches('/').to_string(),
            internal_token,
            fallback_upstream_base: fallback_upstream_base.trim_end_matches('/').to_string(),
            fallback_upstream_key,
            http,
            cache: Arc::new(RwLock::new(None)),
        })
    }

    async fn load_config(&self) -> CachedRelayConfig {
        if let Some(cached) = self.cache.read().await.clone() {
            if cached.fetched_at.elapsed() < CACHE_TTL {
                return cached;
            }
        }

        let url = format!(
            "{}/api/internal/v1/ai/relay-config?tenant_id=default",
            self.core_api_url
        );

        let mut req = self.http.get(&url);
        if !self.internal_token.is_empty() {
            req = req.header("X-Internal-Token", &self.internal_token);
        }

        let fetched = match req.send().await {
            Ok(resp) if resp.status().is_success() => {
                match resp.json::<Value>().await {
                    Ok(body) => {
                        let upstream = body.get("upstream").cloned().unwrap_or(Value::Null);
                        let runtime = body.get("runtime").cloned().unwrap_or(Value::Null);
                        let base = upstream
                            .get("base_url")
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .trim_end_matches('/')
                            .to_string();
                        let key = upstream
                            .get("api_key")
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        let timeout_secs = runtime
                            .get("timeout_seconds")
                            .and_then(|v| v.as_u64())
                            .unwrap_or(60)
                            .clamp(5, 300);

                        if !base.is_empty() {
                            Some(CachedRelayConfig {
                                fetched_at: Instant::now(),
                                upstream_base: base,
                                api_key: key,
                                timeout_secs,
                            })
                        } else {
                            None
                        }
                    }
                    Err(e) => {
                        warn!("relay-config JSON parse failed: {e}");
                        None
                    }
                }
            }
            Ok(resp) => {
                warn!("relay-config HTTP {}", resp.status());
                None
            }
            Err(e) => {
                warn!("relay-config fetch failed: {e}");
                None
            }
        };

        let config = fetched.unwrap_or_else(|| CachedRelayConfig {
            fetched_at: Instant::now(),
            upstream_base: self.fallback_upstream_base.clone(),
            api_key: self.fallback_upstream_key.clone(),
            timeout_secs: 60,
        });

        *self.cache.write().await = Some(config.clone());
        config
    }
}

pub fn create_relay_router(state: Arc<RelayState>) -> Router {
    Router::new()
        .route("/health", get(health))
        .route("/v1/messages", post(proxy_messages))
        .route("/messages", post(proxy_messages))
        .with_state(state)
}

async fn health(State(state): State<Arc<RelayState>>) -> impl IntoResponse {
    let cfg = state.load_config().await;
    Json(json!({
        "status": "ok",
        "service": "bms-ai-relay",
        "upstream_configured": !cfg.upstream_base.is_empty(),
        "upstream_base": cfg.upstream_base,
    }))
}

async fn proxy_messages(
    State(state): State<Arc<RelayState>>,
    headers: HeaderMap,
    body: Bytes,
) -> Response {
    let cfg = state.load_config().await;
    if cfg.upstream_base.is_empty() {
        return (
            StatusCode::BAD_GATEWAY,
            Json(json!({
                "error": {
                    "type": "relay_misconfigured",
                    "message": "No upstream base URL in Model Config or fallback env.",
                }
            })),
        )
            .into_response();
    }

    let url = format!("{}/messages", cfg.upstream_base.trim_end_matches('/'));
    let timeout = Duration::from_secs(cfg.timeout_secs);

    let mut req = state.http.post(&url).timeout(timeout).body(body.to_vec());

    if let Some(ct) = headers.get(axum::http::header::CONTENT_TYPE) {
        req = req.header(axum::http::header::CONTENT_TYPE, ct);
    } else {
        req = req.header(axum::http::header::CONTENT_TYPE, "application/json");
    }
    req = req.header(axum::http::header::ACCEPT, "application/json");
    req = req.header("anthropic-version", "2023-06-01");

    if !cfg.api_key.is_empty() {
        req = req.header(
            axum::http::header::AUTHORIZATION,
            format!("Bearer {}", cfg.api_key),
        );
        req = req.header("x-api-key", &cfg.api_key);
    }

    // Forward a few optional client hints if present (non-auth).
    for name in ["x-app", "user-agent"] {
        if let Some(val) = headers.get(name) {
            req = req.header(name, val);
        }
    }

    match req.send().await {
        Ok(upstream) => {
            let status =
                StatusCode::from_u16(upstream.status().as_u16()).unwrap_or(StatusCode::BAD_GATEWAY);
            let upstream_status = status.as_u16();
            let bytes = upstream.bytes().await.unwrap_or_default();

            if !status.is_success() {
                warn!(
                    "relay upstream_status={} body_len={}",
                    upstream_status,
                    bytes.len()
                );
                // Prefer passthrough body when JSON; else wrap clearly.
                if let Ok(v) = serde_json::from_slice::<Value>(&bytes) {
                    return (status, Json(v)).into_response();
                }
                return (
                    status,
                    Json(json!({
                        "error": {
                            "type": "upstream_error",
                            "upstream_status": upstream_status,
                            "message": String::from_utf8_lossy(&bytes),
                        }
                    })),
                )
                    .into_response();
            }

            (
                status,
                [(axum::http::header::CONTENT_TYPE, "application/json")],
                bytes,
            )
                .into_response()
        }
        Err(e) => {
            warn!("relay upstream request failed: {e}");
            (
                StatusCode::BAD_GATEWAY,
                Json(json!({
                    "error": {
                        "type": "upstream_unreachable",
                        "message": e.to_string(),
                    }
                })),
            )
                .into_response()
        }
    }
}

pub async fn serve_relay(state: Arc<RelayState>, host: String, port: u16) -> anyhow::Result<()> {
    let addr = format!("{host}:{port}");
    info!("🔀 BMS AI Relay listening on http://{addr}");
    let app = create_relay_router(state);
    let listener = tokio::net::TcpListener::bind(&addr).await?;
    axum::serve(listener, app).await?;
    Ok(())
}
