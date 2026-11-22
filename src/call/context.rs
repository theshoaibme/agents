use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

/// Frozen ground-truth for one call. Prefetched once at sim/start.
#[derive(Clone, Debug, Serialize, Deserialize, Default)]
pub struct CallContext {
    pub merchant_name: String,
    pub customer_name: String,
    pub customer_phone: String,
    pub order_id: String,
    pub items_summary: String,
    pub amount: f64,
    pub currency: String,
    pub address: String,
    pub delivery_fee: f64,
    pub profile_id: String,
    pub language: String, // bn | en | mix
    /// Raw prefetch payload (MCP/API) for logging
    #[serde(default)]
    pub prefetch: Value,
}

impl CallContext {
    pub fn demo_cod(merchant: &str, phone: &str) -> Self {
        Self {
            merchant_name: merchant.to_string(),
            customer_name: "Shoaib".to_string(),
            customer_phone: phone.to_string(),
            order_id: "ORD-1001".to_string(),
            items_summary: "1x Black Leather Jacket".to_string(),
            amount: 2450.0,
            currency: "Taka".to_string(),
            address: "Mirpur, Dhaka".to_string(),
            delivery_fee: 70.0,
            profile_id: "cod_confirm".to_string(),
            language: "bn".to_string(),
            prefetch: json!({"source": "demo_fixture"}),
        }
    }

    /// Build from optional JSON body fields + defaults (sim / local prefetch).
    pub fn from_prefetch(merchant: &str, phone: &str, profile_id: &str, raw: Option<&Value>) -> Self {
        let mut ctx = Self::demo_cod(merchant, phone);
        ctx.profile_id = profile_id.to_string();
        ctx.merchant_name = merchant.to_string();
        ctx.customer_phone = phone.to_string();

        if let Some(v) = raw {
            ctx.prefetch = v.clone();
            if let Some(s) = v.get("customer_name").and_then(|x| x.as_str()) {
                ctx.customer_name = s.to_string();
            }
            if let Some(s) = v.get("order_id").and_then(|x| x.as_str()) {
                ctx.order_id = s.to_string();
            }
            if let Some(s) = v.get("items_summary").and_then(|x| x.as_str()) {
                ctx.items_summary = s.to_string();
            }
            if let Some(n) = v.get("amount").and_then(|x| x.as_f64()) {
                ctx.amount = n;
            }
            if let Some(s) = v.get("currency").and_then(|x| x.as_str()) {
                ctx.currency = s.to_string();
            }
            if let Some(s) = v.get("address").and_then(|x| x.as_str()) {
                ctx.address = s.to_string();
            }
            if let Some(n) = v.get("delivery_fee").and_then(|x| x.as_f64()) {
                ctx.delivery_fee = n;
            }
            if let Some(s) = v.get("language").and_then(|x| x.as_str()) {
                ctx.language = s.to_string();
            }
        }
        ctx
    }

    pub fn amount_str(&self) -> String {
        if self.amount.fract() == 0.0 {
            format!("{}", self.amount as i64)
        } else {
            format!("{:.2}", self.amount)
        }
    }

    pub fn delivery_fee_str(&self) -> String {
        if self.delivery_fee.fract() == 0.0 {
            format!("{}", self.delivery_fee as i64)
        } else {
            format!("{:.2}", self.delivery_fee)
        }
    }

    pub fn to_prompt_block(&self) -> String {
        format!(
            "merchant={}\ncustomer={}\nphone={}\norder_id={}\nitems={}\namount={} {}\naddress={}\ndelivery_fee={} {}\nlanguage={}",
            self.merchant_name,
            self.customer_name,
            self.customer_phone,
            self.order_id,
            self.items_summary,
            self.amount_str(),
            self.currency,
            self.address,
            self.delivery_fee_str(),
            self.currency,
            self.language
        )
    }
}
