use super::{guard::TelephonyGuard, pers::CallPersonas};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::time::SystemTime;

#[derive(Clone, Debug, Deserialize)]
pub struct CallDispatchRequest {
    pub tenant_id: Option<String>,
    pub customer_phone: String,
    pub customer_name: Option<String>,
    pub persona_mode: Option<String>,
    pub order_summary: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct CallDispatchResult {
    pub call_id: String,
    pub status: String,
    pub customer_phone: String,
    pub persona_used: String,
    pub message: String,
    pub details: Value,
}

pub struct CallDispatcher;

impl CallDispatcher {
    pub fn dispatch(req: &CallDispatchRequest, dnc_list: &[&str], merchant_name: &str) -> Result<CallDispatchResult, String> {
        // Enforce safety guardrails (DNC & Calling window)
        TelephonyGuard::can_make_outbound_call(&req.customer_phone, dnc_list)?;

        let persona_mode = req
            .persona_mode
            .as_deref()
            .unwrap_or("friendly")
            .to_lowercase();

        let prompt = CallPersonas::get_prompt(&persona_mode, merchant_name);
        let now = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs();

        let call_id = format!("call_{now}_{}", &req.customer_phone.replace('+', ""));

        Ok(CallDispatchResult {
            call_id: call_id.clone(),
            status: "queued".to_string(),
            customer_phone: req.customer_phone.clone(),
            persona_used: persona_mode.clone(),
            message: format!("Autonomous outbound call enqueued in {persona_mode} mode."),
            details: json!({
                "call_id": call_id,
                "persona_prompt": prompt,
                "order_context": req.order_summary,
                "customer_name": req.customer_name
            }),
        })
    }
}
