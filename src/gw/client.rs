use super::types::ChatMessage;
use crate::conf::AppConfig;
use anyhow::{anyhow, Result};
use reqwest::{header, Client};
use serde_json::{json, Value};
use std::time::Duration;
use tracing::error;

#[derive(Clone)]
pub struct AgentRouterGateway {
    pub client: Client,
    pub config: AppConfig,
    pub base_url: String,
    pub api_key: String,
    pub default_fast_model: String,
    pub default_standard_model: String,
    pub default_reasoning_model: String,
}

impl AgentRouterGateway {
    pub fn new(config: &AppConfig) -> Result<Self> {
        let mut headers = header::HeaderMap::new();

        let auth_val = format!("Bearer {}", config.agentrouter_api_key);
        headers.insert(
            header::AUTHORIZATION,
            header::HeaderValue::from_str(&auth_val)?,
        );
        headers.insert(
            header::HeaderName::from_static("x-api-key"),
            header::HeaderValue::from_str(&config.agentrouter_api_key)?,
        );
        headers.insert(
            header::USER_AGENT,
            header::HeaderValue::from_str(&config.agentrouter_user_agent)?,
        );
        headers.insert(
            header::HeaderName::from_static("x-app"),
            header::HeaderValue::from_str(&config.agentrouter_app_header)?,
        );
        headers.insert(
            header::HeaderName::from_static("anthropic-version"),
            header::HeaderValue::from_static("2023-06-01"),
        );
        headers.insert(
            header::CONTENT_TYPE,
            header::HeaderValue::from_static("application/json"),
        );
        headers.insert(
            header::ACCEPT,
            header::HeaderValue::from_static("application/json"),
        );

        let client = Client::builder()
            .default_headers(headers)
            .timeout(Duration::from_secs(60))
            .pool_max_idle_per_host(20)
            .pool_idle_timeout(Duration::from_secs(90))
            .build()?;

        Ok(Self {
            client,
            config: config.clone(),
            base_url: config.agentrouter_base_url.trim_end_matches('/').to_string(),
            api_key: config.agentrouter_api_key.clone(),
            default_fast_model: config.model_fast.clone(),
            default_standard_model: config.model_standard.clone(),
            default_reasoning_model: config.model_reasoning.clone(),
        })
    }

    pub async fn generate_message(
        &self,
        model: &str,
        messages: &[ChatMessage],
        system: Option<&str>,
        max_tokens: Option<u32>,
        temperature: Option<f32>,
    ) -> Result<String> {
        let resolved = super::providers::MultiModelRouter::resolve(model, &self.config);
        if resolved.provider != "agentrouter" {
            return super::providers::MultiModelRouter::dispatch_with_fallback(
                &self.client,
                &self.config,
                model,
                messages,
                system,
                max_tokens,
                temperature,
            )
            .await;
        }
        let url = format!("{}/messages", self.base_url);

        let mut payload = json!({
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens.unwrap_or(1024),
        });

        if !model.contains("6.1") && !model.contains("reason") {
            if let Some(temp) = temperature {
                payload["temperature"] = json!(temp);
            }
        }

        if let Some(sys) = system {
            payload["system"] = json!(sys);
        }

        let resp = self.client.post(&url).json(&payload).send().await?;

        if !resp.status().is_success() {
            let status = resp.status();
            let body = resp.text().await.unwrap_or_default();
            error!("AgentRouter request failed with status {status}: {body}");
            return Err(anyhow!("AgentRouter error {status}: {body}"));
        }

        let body: Value = resp.json().await?;

        if let Some(text) = body["content"][0]["text"].as_str() {
            return Ok(text.to_string());
        }

        if let Some(choices) = body["choices"].as_array() {
            if let Some(first) = choices.first() {
                if let Some(content) = first["message"]["content"].as_str() {
                    return Ok(content.to_string());
                }
            }
        }

        Ok(body.to_string())
    }

    pub async fn generate_json(
        &self,
        model: &str,
        messages: &[ChatMessage],
        system: Option<&str>,
        max_tokens: Option<u32>,
    ) -> Result<Value> {
        let json_sys = match system {
            Some(s) => format!("{s}\n\nYou MUST reply strictly with a valid JSON object. Do not include markdown codeblocks, thinking blocks, or conversational filler."),
            None => "You MUST reply strictly with a valid JSON object. Do not include markdown codeblocks or thinking blocks.".to_string(),
        };

        let raw_text = self
            .generate_message(model, messages, Some(&json_sys), max_tokens, None)
            .await?;

        let cleaned = Self::extract_json_substring(&raw_text);

        match serde_json::from_str::<Value>(&cleaned) {
            Ok(v) => Ok(v),
            Err(e) => {
                error!("Failed to parse JSON response: {e}. Raw was: {raw_text}");
                Ok(json!({
                    "action": "final_answer",
                    "content": raw_text
                }))
            }
        }
    }

    fn extract_json_substring(text: &str) -> String {
        let trimmed = text.trim();

        if let Some(start) = trimmed.find("```json") {
            let after = &trimmed[start + 7..];
            if let Some(end) = after.find("```") {
                return after[..end].trim().to_string();
            }
        }

        if let Some(start) = trimmed.find('{') {
            if let Some(end) = trimmed.rfind('}') {
                if end > start {
                    return trimmed[start..=end].to_string();
                }
            }
        }

        trimmed.to_string()
    }
}
