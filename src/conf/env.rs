use std::env;

#[derive(Clone, Debug)]
pub struct AppConfig {
    pub port: u16,
    pub host: String,
    pub relay_port: u16,
    /// Agent gateway target — local AI relay by default.
    pub agentrouter_base_url: String,
    /// Local relay token (loopback trust); real upstream key lives in Model Config.
    pub agentrouter_api_key: String,
    pub agentrouter_user_agent: String,
    pub agentrouter_app_header: String,
    /// Fallback upstream used by the relay when Core Model Config has no base URL.
    pub upstream_base_url: String,
    pub upstream_api_key: String,
    pub model_fast: String,
    pub model_standard: String,
    pub model_reasoning: String,
    pub core_api_url: String,
    pub internal_api_token: String,
    pub fb_app_secret: String,
    pub fb_verify_token: String,
    pub fb_page_access_token: String,
}

impl AppConfig {
    pub fn from_env() -> Self {
        dotenvy::dotenv().ok();

        let upstream_base_url = env::var("AGENTROUTER_UPSTREAM_BASE_URL")
            .or_else(|_| env::var("UPSTREAM_BASE_URL"))
            .unwrap_or_else(|_| "https://agentrouter.org/v1".to_string());
        let upstream_api_key = env::var("AGENTROUTER_UPSTREAM_API_KEY")
            .or_else(|_| env::var("UPSTREAM_API_KEY"))
            .or_else(|_| env::var("AGENTROUTER_API_KEY"))
            .unwrap_or_default();

        Self {
            port: env::var("PORT")
                .ok()
                .and_then(|p| p.parse().ok())
                .unwrap_or(8001),
            host: env::var("HOST").unwrap_or_else(|_| "0.0.0.0".to_string()),
            relay_port: env::var("RELAY_PORT")
                .ok()
                .and_then(|p| p.parse().ok())
                .unwrap_or(8004),
            agentrouter_base_url: env::var("AGENTROUTER_BASE_URL")
                .unwrap_or_else(|_| "http://127.0.0.1:8004/v1".to_string()),
            agentrouter_api_key: env::var("AGENTROUTER_RELAY_TOKEN")
                .unwrap_or_else(|_| "local-relay".to_string()),
            agentrouter_user_agent: env::var("AGENTROUTER_USER_AGENT")
                .unwrap_or_else(|_| "claude-cli/2.1.158 (external, sdk-cli)".to_string()),
            agentrouter_app_header: env::var("AGENTROUTER_APP_HEADER")
                .unwrap_or_else(|_| "cli".to_string()),
            upstream_base_url,
            upstream_api_key,
            model_fast: env::var("MODEL_FAST")
                .unwrap_or_else(|_| "gpt-5.6-sol".to_string()),
            model_standard: env::var("MODEL_STANDARD")
                .unwrap_or_else(|_| "gpt-5.6-sol".to_string()),
            model_reasoning: env::var("MODEL_REASONING")
                .unwrap_or_else(|_| "gpt-6.1-sol".to_string()),
            core_api_url: env::var("CORE_API_URL")
                .unwrap_or_else(|_| "http://localhost:8000".to_string()),
            internal_api_token: env::var("INTERNAL_API_TOKEN")
                .or_else(|_| env::var("BMS_INTERNAL_TOKEN"))
                .or_else(|_| env::var("INTERNAL_SERVICE_TOKEN"))
                .unwrap_or_default(),
            fb_app_secret: env::var("FB_APP_SECRET")
                .unwrap_or_else(|_| "bms_fb_secret_key_demo".to_string()),
            fb_verify_token: env::var("FB_VERIFY_TOKEN")
                .unwrap_or_else(|_| "bms_verify_token".to_string()),
            fb_page_access_token: env::var("FB_PAGE_ACCESS_TOKEN")
                .unwrap_or_else(|_| "".to_string()),
        }
    }
}
