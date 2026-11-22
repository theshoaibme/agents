use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Clone, Debug, Deserialize)]
pub struct WebhookVerificationQuery {
    #[serde(rename = "hub.mode")]
    pub mode: Option<String>,
    #[serde(rename = "hub.verify_token")]
    pub verify_token: Option<String>,
    #[serde(rename = "hub.challenge")]
    pub challenge: Option<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FacebookEventPayload {
    pub object: String,
    pub entry: Vec<Value>,
}

pub struct FacebookWebhook;

impl FacebookWebhook {
    pub fn verify_challenge(query: &WebhookVerificationQuery, expected_token: &str) -> Option<String> {
        if let (Some(mode), Some(token), Some(challenge)) = (
            query.mode.as_deref(),
            query.verify_token.as_deref(),
            query.challenge.as_deref(),
        ) {
            if mode == "subscribe" && token == expected_token {
                return Some(challenge.to_string());
            }
        }
        None
    }

    pub fn extract_messages(payload: &FacebookEventPayload) -> Vec<(String, String)> {
        let mut results = Vec::new();

        for entry in &payload.entry {
            if let Some(messaging) = entry.get("messaging").and_then(|m| m.as_array()) {
                for msg_event in messaging {
                    let sender_id = msg_event["sender"]["id"]
                        .as_str()
                        .unwrap_or("")
                        .to_string();
                    let text = msg_event["message"]["text"]
                        .as_str()
                        .unwrap_or("")
                        .to_string();

                    if !sender_id.is_empty() && !text.is_empty() {
                        results.push((sender_id, text));
                    }
                }
            }
        }

        results
    }
}
