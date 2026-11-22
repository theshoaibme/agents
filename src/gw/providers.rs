use super::types::ChatMessage;
use crate::conf::AppConfig;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::fs;
use tracing::warn;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ModelCatalogEntry {
    pub ref_name: String,
    pub id: String,
    pub provider: String,
    pub protocol: String,
    pub path: String,
    pub cost_tier: String,
    pub fallback_ref: Option<String>,
    pub configured: bool,
}

#[derive(Clone, Debug)]
pub struct ResolvedModel {
    pub provider: String,
    pub protocol: String,
    pub model_id: String,
    pub base_url: String,
    pub api_key: String,
    pub fallback_ref: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Default)]
struct ModelsYaml {
    #[serde(default)]
    providers: HashMap<String, ProviderYaml>,
    #[serde(default)]
    models: HashMap<String, ModelYaml>,
}

#[derive(Clone, Debug, Deserialize, Default)]
struct ProviderYaml {
    #[serde(default)]
    protocol: String,
    #[serde(default)]
    base_url_env: String,
    #[serde(default)]
    default_base_url: String,
    #[serde(default)]
    api_key_env: String,
}

#[derive(Clone, Debug, Deserialize, Default)]
struct ModelYaml {
    #[serde(default)]
    provider: String,
    #[serde(default)]
    id_env: Option<String>,
    #[serde(default)]
    default_id: String,
    #[serde(default)]
    path: String,
    #[serde(default)]
    cost_tier: String,
    #[serde(default)]
    fallback_ref: Option<String>,
}

pub struct MultiModelRouter;

impl MultiModelRouter {
    fn load_yaml() -> ModelsYaml {
        let candidates = ["config/models.yaml", "agents/config/models.yaml"];
        for path in candidates {
            if let Ok(raw) = fs::read_to_string(path) {
                if let Ok(parsed) = serde_yaml::from_str::<ModelsYaml>(&raw) {
                    return parsed;
                }
            }
        }
        ModelsYaml::default()
    }

    pub fn list_catalog(config: &AppConfig) -> Vec<ModelCatalogEntry> {
        let yaml = Self::load_yaml();
        let mut out = Vec::new();
        for (ref_name, m) in &yaml.models {
            let prov_name = if m.provider.is_empty() {
                "agentrouter".to_string()
            } else {
                m.provider.clone()
            };
            let prov = yaml.providers.get(&prov_name);
            let protocol = prov
                .map(|p| p.protocol.clone())
                .filter(|s| !s.is_empty())
                .unwrap_or_else(|| "anthropic".to_string());
            let model_id = m
                .id_env
                .as_deref()
                .and_then(|e| std::env::var(e).ok())
                .filter(|v| !v.is_empty())
                .unwrap_or_else(|| m.default_id.clone());
            let configured = if prov_name == "ollama" {
                true
            } else if prov_name == "agentrouter" {
                !config.agentrouter_api_key.is_empty()
            } else {
                prov.and_then(|p| std::env::var(&p.api_key_env).ok())
                    .map(|v| !v.is_empty())
                    .unwrap_or(false)
            };
            out.push(ModelCatalogEntry {
                ref_name: ref_name.clone(),
                id: model_id,
                provider: prov_name,
                protocol,
                path: m.path.clone(),
                cost_tier: m.cost_tier.clone(),
                fallback_ref: m.fallback_ref.clone(),
                configured,
            });
        }
        out
    }

    pub fn resolve(model_or_ref: &str, config: &AppConfig) -> ResolvedModel {
        let yaml = Self::load_yaml();
        let trimmed = model_or_ref.trim();
        let (explicit_prov, target) = if let Some((p, m)) = trimmed.split_once('/') {
            if !yaml.models.contains_key(trimmed) {
                (Some(p.to_string()), m.to_string())
            } else {
                (None, trimmed.to_string())
            }
        } else {
            (None, trimmed.to_string())
        };

        let matched = yaml.models.get(&target).or_else(|| {
            yaml.models.values().find(|m| {
                m.default_id == target
                    || m.id_env
                        .as_deref()
                        .and_then(|e| std::env::var(e).ok())
                        .as_deref()
                        == Some(target.as_str())
            })
        });

        let prov_name = explicit_prov
            .or_else(|| matched.map(|m| m.provider.clone()).filter(|s| !s.is_empty()))
            .unwrap_or_else(|| "agentrouter".to_string());

        let prov = yaml.providers.get(&prov_name);
        let protocol = prov
            .map(|p| p.protocol.clone())
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| {
                if prov_name == "agentrouter" {
                    "anthropic".to_string()
                } else if prov_name == "gemini" {
                    "gemini".to_string()
                } else {
                    "openai".to_string()
                }
            });

        let base_url = prov
            .and_then(|p| std::env::var(&p.base_url_env).ok())
            .filter(|v| !v.is_empty())
            .or_else(|| prov.map(|p| p.default_base_url.clone()).filter(|s| !s.is_empty()))
            .unwrap_or_else(|| config.agentrouter_base_url.clone())
            .trim_end_matches('/')
            .to_string();

        let api_key = prov
            .and_then(|p| std::env::var(&p.api_key_env).ok())
            .filter(|v| !v.is_empty())
            .unwrap_or_else(|| {
                if prov_name == "agentrouter" {
                    config.agentrouter_api_key.clone()
                } else {
                    String::new()
                }
            });

        let model_id = matched
            .and_then(|m| {
                m.id_env
                    .as_deref()
                    .and_then(|e| std::env::var(e).ok())
                    .filter(|v| !v.is_empty())
                    .or_else(|| Some(m.default_id.clone()))
            })
            .unwrap_or(target);

        ResolvedModel {
            provider: prov_name,
            protocol,
            model_id,
            base_url,
            api_key,
            fallback_ref: matched.and_then(|m| m.fallback_ref.clone()),
        }
    }

    pub fn build_url(spec: &ResolvedModel) -> String {
        match spec.protocol.as_str() {
            "anthropic" => format!("{}/messages", spec.base_url),
            "gemini" => {
                if spec.api_key.is_empty() {
                    format!("{}/models/{}:generateContent", spec.base_url, spec.model_id)
                } else {
                    format!(
                        "{}/models/{}:generateContent?key={}",
                        spec.base_url, spec.model_id, spec.api_key
                    )
                }
            }
            _ => format!("{}/chat/completions", spec.base_url),
        }
    }

    pub fn build_payload(
        spec: &ResolvedModel,
        messages: &[ChatMessage],
        system: Option<&str>,
        max_tokens: Option<u32>,
        temperature: Option<f32>,
    ) -> Value {
        let tokens = max_tokens.unwrap_or(1024);
        match spec.protocol.as_str() {
            "anthropic" => {
                let mut payload = json!({
                    "model": spec.model_id,
                    "messages": messages,
                    "max_tokens": tokens,
                });
                if !spec.model_id.contains("6.1") && !spec.model_id.contains("reason") {
                    if let Some(t) = temperature {
                        payload["temperature"] = json!(t);
                    }
                }
                if let Some(sys) = system {
                    payload["system"] = json!(sys);
                }
                payload
            }
            "gemini" => {
                let contents: Vec<Value> = messages
                    .iter()
                    .map(|m| {
                        json!({
                            "role": if m.role == "assistant" { "model" } else { "user" },
                            "parts": [{ "text": m.content }]
                        })
                    })
                    .collect();
                let mut gen_cfg = json!({ "maxOutputTokens": tokens });
                if let Some(t) = temperature {
                    gen_cfg["temperature"] = json!(t);
                }
                let mut payload = json!({
                    "contents": contents,
                    "generationConfig": gen_cfg,
                });
                if let Some(sys) = system {
                    payload["systemInstruction"] = json!({ "parts": [{ "text": sys }] });
                }
                payload
            }
            _ => {
                let mut oai_msgs: Vec<Value> = Vec::new();
                if let Some(sys) = system {
                    oai_msgs.push(json!({ "role": "system", "content": sys }));
                }
                for m in messages {
                    oai_msgs.push(json!({ "role": m.role, "content": m.content }));
                }
                let mut payload = json!({
                    "model": spec.model_id,
                    "messages": oai_msgs,
                    "max_tokens": tokens,
                });
                if let Some(t) = temperature {
                    payload["temperature"] = json!(t);
                }
                payload
            }
        }
    }

    pub fn extract_text(protocol: &str, body: &Value) -> Option<String> {
        match protocol {
            "anthropic" => body["content"][0]["text"].as_str().map(|s| s.to_string()),
            "gemini" => body["candidates"][0]["content"]["parts"][0]["text"]
                .as_str()
                .map(|s| s.to_string()),
            _ => body["choices"][0]["message"]["content"]
                .as_str()
                .map(|s| s.to_string()),
        }
    }

    pub async fn dispatch_with_fallback(
        client: &reqwest::Client,
        config: &AppConfig,
        model_or_ref: &str,
        messages: &[ChatMessage],
        system: Option<&str>,
        max_tokens: Option<u32>,
        temperature: Option<f32>,
    ) -> anyhow::Result<String> {
        let mut visited = std::collections::HashSet::new();
        let mut current = Some(model_or_ref.to_string());
        let mut last_err = None;

        while let Some(target) = current {
            if !visited.insert(target.clone()) {
                break;
            }
            let spec = Self::resolve(&target, config);
            let url = Self::build_url(&spec);
            let payload = Self::build_payload(&spec, messages, system, max_tokens, temperature);

            let mut req = client.post(&url).json(&payload);
            if spec.provider == "opencode" {
                req = req.header(reqwest::header::USER_AGENT, "opencode/1.0");
            }
            if spec.protocol == "openai" && !spec.api_key.is_empty() {
                req = req.bearer_auth(&spec.api_key);
            }

            match req.send().await {
                Ok(resp) if resp.status().is_success() => {
                    let body: Value = resp.json().await?;
                    if let Some(text) = Self::extract_text(&spec.protocol, &body) {
                        return Ok(text);
                    }
                    return Ok(body.to_string());
                }
                Ok(resp) => {
                    let status = resp.status();
                    let err_body = resp.text().await.unwrap_or_default();
                    warn!(
                        "Provider {} ({}) returned {status}, trying fallback",
                        spec.provider, spec.model_id
                    );
                    last_err = Some(anyhow::anyhow!("{} error {status}: {err_body}", spec.provider));
                }
                Err(e) => {
                    warn!("Provider {} ({}) transport error: {e}", spec.provider, spec.model_id);
                    last_err = Some(e.into());
                }
            }
            current = spec.fallback_ref;
        }

        Err(last_err.unwrap_or_else(|| anyhow::anyhow!("No model available")))
    }
}
