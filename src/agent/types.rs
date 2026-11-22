use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ExecutionStep {
    pub step: usize,
    pub action: String,
    pub parameters: Option<Value>,
    pub result: Option<Value>,
    pub duration_ms: f64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct AgentResponse {
    pub agent: String,
    pub routed_agent: String,
    pub status: String,
    pub model_used: String,
    pub total_latency_ms: f64,
    pub output: String,
    pub data: Value,
    pub steps: Vec<ExecutionStep>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub rbac_denied: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub ask_permission: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub required_permissions: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub actions: Option<Value>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub needs_confirm: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub seen: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub seen_message_ids: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub superseded: bool,
}
