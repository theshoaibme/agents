use serde::{Deserialize, Serialize};
use std::fs;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ClientBusinessContext {
    pub business_name: String,
    pub business_tagline: Option<String>,
    pub store_locations: Option<String>,
    pub operating_hours: Option<String>,
    pub support_phone: Option<String>,
    pub support_email: Option<String>,
    pub delivery_fee_inside: f64,
    pub delivery_fee_outside: f64,
    pub return_policy: Option<String>,
    pub currency: String,
    pub wholesale_threshold: u32,
    pub mfs_accounts: Option<String>,
    pub default_lead_time_days: u32,
    pub safety_stock_days: u32,
    pub operating_market: String,
    pub max_discount_percent: u32,
    pub max_auto_refund_limit: f64,
    pub custom_instructions: Option<String>,
}

impl Default for ClientBusinessContext {
    fn default() -> Self {
        let paths = [
            "prompts/ctx/default.json",
            "agent/prompts/ctx/default.json",
            "prompts/default_context.json",
            "agent/prompts/default_context.json",
        ];
        for p in paths {
            if let Ok(content) = fs::read_to_string(p) {
                if let Ok(ctx) = serde_json::from_str::<ClientBusinessContext>(&content) {
                    return ctx;
                }
            }
        }

        Self {
            business_name: String::new(),
            business_tagline: None,
            store_locations: None,
            operating_hours: None,
            support_phone: None,
            support_email: None,
            delivery_fee_inside: 0.0,
            delivery_fee_outside: 0.0,
            return_policy: None,
            currency: "BDT".to_string(),
            wholesale_threshold: 0,
            mfs_accounts: None,
            default_lead_time_days: 0,
            safety_stock_days: 0,
            operating_market: String::new(),
            max_discount_percent: 0,
            max_auto_refund_limit: 0.0,
            custom_instructions: None,
        }
    }
}
