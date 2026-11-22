use super::ctx::ClientBusinessContext;
use serde_json::Value;
use std::{collections::HashMap, fs, path::Path, sync::RwLock};
use tracing::error;

#[derive(Clone)]
pub struct PromptManager {
    base_dir: String,
    cache: std::sync::Arc<RwLock<HashMap<String, String>>>,
    /// logical key → relative path under prompts/ (from map.json)
    key_paths: std::sync::Arc<RwLock<HashMap<String, String>>>,
}

impl PromptManager {
    pub fn new(base_dir: &str) -> Self {
        let mgr = Self {
            base_dir: base_dir.to_string(),
            cache: std::sync::Arc::new(RwLock::new(HashMap::new())),
            key_paths: std::sync::Arc::new(RwLock::new(HashMap::new())),
        };
        mgr.load_map();
        mgr
    }

    fn load_map(&self) {
        let candidates = [
            format!("{}/map.json", self.base_dir),
            "prompts/map.json".to_string(),
            "agent/prompts/map.json".to_string(),
        ];
        for p in &candidates {
            if let Ok(raw) = fs::read_to_string(p) {
                if let Ok(val) = serde_json::from_str::<Value>(&raw) {
                    let mut map = self.key_paths.write().unwrap();
                    if let Some(keys) = val.get("keys").and_then(|k| k.as_object()) {
                        for (key, meta) in keys {
                            if let Some(path) = meta.get("path").and_then(|p| p.as_str()) {
                                map.insert(key.clone(), path.to_string());
                            }
                        }
                    }
                    return;
                }
            }
        }
        error!("prompts/map.json not found — prompt resolution will fall back to legacy flat paths");
    }

    fn resolve_path(&self, prompt_name: &str) -> Vec<String> {
        let mut paths = Vec::new();
        if let Some(rel) = self.key_paths.read().unwrap().get(prompt_name).cloned() {
            paths.push(format!("{}/{}", self.base_dir, rel));
            paths.push(format!("prompts/{rel}"));
            paths.push(format!("agent/prompts/{rel}"));
        }
        // Legacy flat fallbacks (pre-reorg)
        paths.push(format!("{}/{}.prompt.md", self.base_dir, prompt_name));
        paths.push(format!("prompts/{}.prompt.md", prompt_name));
        paths.push(format!("agent/prompts/{}.prompt.md", prompt_name));
        paths
    }

    pub fn load_template(&self, prompt_name: &str) -> String {
        {
            let cache = self.cache.read().unwrap();
            if let Some(template) = cache.get(prompt_name) {
                return template.clone();
            }
        }

        let paths_to_try = self.resolve_path(prompt_name);

        for p in &paths_to_try {
            if Path::new(p).exists() {
                if let Ok(content) = fs::read_to_string(p) {
                    let mut cache = self.cache.write().unwrap();
                    cache.insert(prompt_name.to_string(), content.clone());
                    return content;
                }
            }
        }

        if prompt_name != "fallback" {
            let fallback_content = self.load_template("fallback");
            let mut cache = self.cache.write().unwrap();
            cache.insert(prompt_name.to_string(), fallback_content.clone());
            return fallback_content;
        }

        error!(
            "Prompt template file not found for '{}', checked: {:?}",
            prompt_name, paths_to_try
        );
        String::new()
    }

    pub fn render(&self, prompt_name: &str, ctx: &ClientBusinessContext) -> String {
        let raw = self.load_template(prompt_name);
        Self::apply_variables(&raw, ctx)
    }

    pub fn render_tool_instruction(&self, tool_schemas: &[String]) -> String {
        let raw = self.load_template("tool_instruction");
        raw.replace("{{tool_schemas}}", &format!("{tool_schemas:?}"))
    }

    pub fn render_tool_turn_assistant(&self, action: &str, params: &serde_json::Value) -> String {
        let raw = self.load_template("tool_turn_assistant");
        raw.replace("{{action}}", action)
            .replace("{{parameters}}", &params.to_string())
    }

    pub fn render_tool_turn_user(&self, tool_result: &serde_json::Value) -> String {
        let raw = self.load_template("tool_turn_user");
        raw.replace("{{tool_result}}", &tool_result.to_string())
    }

    pub fn render_synthesis(&self, system_prompt: &str, tool_result: &serde_json::Value) -> String {
        let raw = self.load_template("synthesis");
        raw.replace("{{system_prompt}}", system_prompt)
            .replace("{{tool_result}}", &tool_result.to_string())
    }

    pub fn render_error_recovery(&self, ctx: &ClientBusinessContext) -> String {
        self.render("error_recovery", ctx)
    }

    pub fn render_guardrail_blocked(&self, ctx: &ClientBusinessContext) -> String {
        self.render("guardrail_blocked", ctx)
    }

    pub fn render_price_note(&self, price: f64, currency: &str) -> String {
        let raw = self.load_template("authorized_price_note");
        raw.replace("{{authorized_price}}", &price.to_string())
            .replace("{{currency}}", currency)
    }

    fn apply_variables(template: &str, ctx: &ClientBusinessContext) -> String {
        let mut rendered = template.to_string();

        let replacements = [
            ("{{business_name}}", ctx.business_name.as_str()),
            ("{{currency}}", ctx.currency.as_str()),
            ("{{operating_market}}", ctx.operating_market.as_str()),
            (
                "{{store_locations}}",
                ctx.store_locations.as_deref().unwrap_or(""),
            ),
            (
                "{{operating_hours}}",
                ctx.operating_hours.as_deref().unwrap_or(""),
            ),
            (
                "{{support_phone}}",
                ctx.support_phone.as_deref().unwrap_or(""),
            ),
            (
                "{{support_email}}",
                ctx.support_email.as_deref().unwrap_or(""),
            ),
            (
                "{{return_policy}}",
                ctx.return_policy.as_deref().unwrap_or(""),
            ),
            (
                "{{mfs_accounts}}",
                ctx.mfs_accounts.as_deref().unwrap_or(""),
            ),
        ];

        for (k, v) in replacements {
            rendered = rendered.replace(k, v);
        }

        rendered = rendered.replace("{{delivery_fee_inside}}", &ctx.delivery_fee_inside.to_string());
        rendered = rendered.replace("{{delivery_fee_outside}}", &ctx.delivery_fee_outside.to_string());
        rendered = rendered.replace("{{wholesale_threshold}}", &ctx.wholesale_threshold.to_string());
        rendered = rendered.replace("{{default_lead_time_days}}", &ctx.default_lead_time_days.to_string());
        rendered = rendered.replace("{{safety_stock_days}}", &ctx.safety_stock_days.to_string());
        rendered = rendered.replace("{{max_discount_percent}}", &ctx.max_discount_percent.to_string());
        rendered = rendered.replace("{{max_auto_refund_limit}}", &ctx.max_auto_refund_limit.to_string());

        if let Some(ref tag) = ctx.business_tagline {
            if let Some(start) = rendered.find("{{#if business_tagline}}") {
                if let Some(rel_end) = rendered[start..].find("{{/if}}") {
                    let end_tag = start + rel_end + "{{/if}}".len();
                    let block = &rendered[start..end_tag];
                    let expanded = block
                        .replace("{{#if business_tagline}}", "")
                        .replace("{{/if}}", "")
                        .replace("{{business_tagline}}", tag);
                    rendered.replace_range(start..end_tag, &expanded);
                }
            }
        } else {
            while let Some(start) = rendered.find("{{#if business_tagline}}") {
                if let Some(rel_end) = rendered[start..].find("{{/if}}") {
                    let end_tag = start + rel_end + "{{/if}}".len();
                    rendered.replace_range(start..end_tag, "");
                } else {
                    break;
                }
            }
        }

        if let Some(ref inst) = ctx.custom_instructions {
            if let Some(start) = rendered.find("{{#if custom_instructions}}") {
                if let Some(rel_end) = rendered[start..].find("{{/if}}") {
                    let end_tag = start + rel_end + "{{/if}}".len();
                    let block = &rendered[start..end_tag];
                    let expanded = block
                        .replace("{{#if custom_instructions}}", "")
                        .replace("{{/if}}", "")
                        .replace("{{custom_instructions}}", inst);
                    rendered.replace_range(start..end_tag, &expanded);
                }
            }
        } else {
            while let Some(start) = rendered.find("{{#if custom_instructions}}") {
                if let Some(rel_end) = rendered[start..].find("{{/if}}") {
                    let end_tag = start + rel_end + "{{/if}}".len();
                    rendered.replace_range(start..end_tag, "");
                } else {
                    break;
                }
            }
        }

        rendered
    }
}
