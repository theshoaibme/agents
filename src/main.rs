use agent::{
    agent::AgentOrchestrator,
    conf::AppConfig,
    gw::AgentRouterGateway,
    relay::{serve_relay, RelayState},
    route::{create_router, AppState},
};
use std::sync::Arc;
use tower_http::cors::{Any, CorsLayer};
use tower_http::trace::TraceLayer;
use tracing::{error, info};
use tracing_subscriber::{layer::SubscriberExt, util::SubscriberInitExt};

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::registry()
        .with(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "info,agent=debug,tower_http=info".into()),
        )
        .with(tracing_subscriber::fmt::layer())
        .init();

    let config = Arc::new(AppConfig::from_env());
    info!("🚀 Initializing BMS Dedicated Multi-Agent Autonomous Engine v2.0...");
    info!("Gateway endpoint (relay): {}", config.agentrouter_base_url);
    info!("Relay listen port: {}", config.relay_port);
    info!("Upstream fallback: {}", config.upstream_base_url);
    info!("Tier 1 (Fast): {}", config.model_fast);
    info!("Tier 2 (Standard): {}", config.model_standard);
    info!("Tier 3 (Reasoning): {}", config.model_reasoning);

    let gateway = AgentRouterGateway::new(&config)?;
    let orchestrator = Arc::new(AgentOrchestrator::new(gateway));

    let state = Arc::new(AppState {
        config: config.clone(),
        orchestrator,
        sim_store: agent::call::new_shared_store(),
        memory_store: agent::session::SessionMemoryStore::new(),
    });

    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods(Any)
        .allow_headers(Any);

    let app = create_router(state)
        .layer(cors)
        .layer(TraceLayer::new_for_http());

    let relay_state = Arc::new(RelayState::new(
        config.core_api_url.clone(),
        config.internal_api_token.clone(),
        config.upstream_base_url.clone(),
        config.upstream_api_key.clone(),
    )?);

    let relay_host = config.host.clone();
    let relay_port = config.relay_port;
    tokio::spawn(async move {
        if let Err(e) = serve_relay(relay_state, relay_host, relay_port).await {
            error!("AI relay terminated: {e:#}");
        }
    });

    let addr = format!("{}:{}", config.host, config.port);
    info!("📡 BMS Agent Server listening on http://{}", addr);

    let listener = tokio::net::TcpListener::bind(&addr).await?;
    axum::serve(listener, app).await?;

    Ok(())
}
