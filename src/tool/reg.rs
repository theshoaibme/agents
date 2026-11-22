use super::{
    cat::{lookup_product_stock, search_catalog},
    courier::{calculate_courier_charge, track_consignment},
    crm::get_customer_crm,
    inv::calculate_reorder_level,
    mfs::{verify_mfs_payment, verify_mfs_trxid},
    ord::{get_order_status, parse_bangladesh_address},
};
use anyhow::{anyhow, Result};
use serde_json::{json, Value};
use std::collections::HashMap;

type ToolFn = fn(&Value) -> Value;

#[derive(Clone)]
pub struct ToolRegistry {
    tools: HashMap<String, ToolFn>,
    schemas: Vec<String>,
}

impl ToolRegistry {
    pub fn new() -> Self {
        let mut tools: HashMap<String, ToolFn> = HashMap::new();
        let mut schemas = Vec::new();

        // 1. Catalog & Stock
        tools.insert("lookup_product_stock".to_string(), lookup_product_stock);
        schemas.push("lookup_product_stock(sku: str)".to_string());

        tools.insert("search_catalog".to_string(), search_catalog);
        schemas.push("search_catalog(query: str, category: str, max_price: float)".to_string());

        // 2. Orders & Addresses
        tools.insert("get_order_status".to_string(), get_order_status);
        schemas.push("get_order_status(order_id: str)".to_string());

        tools.insert("parse_bangladesh_address".to_string(), parse_bangladesh_address);
        schemas.push("parse_bangladesh_address(raw_address: str)".to_string());

        // 3. CRM
        tools.insert("get_customer_crm".to_string(), get_customer_crm);
        schemas.push("get_customer_crm(phone_or_email: str)".to_string());

        // 4. Logistics & Shipping
        tools.insert("calculate_courier_charge".to_string(), calculate_courier_charge);
        schemas.push("calculate_courier_charge(district: str, weight_kg: float)".to_string());

        tools.insert("track_consignment".to_string(), track_consignment);
        schemas.push("track_consignment(tracking_code: str, courier: str)".to_string());

        // 5. Payment MFS
        tools.insert("verify_mfs_payment".to_string(), verify_mfs_payment);
        schemas.push("verify_mfs_payment(trx_id: str, expected_amount: float, provider: str)".to_string());
        tools.insert("verify_mfs_trxid".to_string(), verify_mfs_trxid);
        schemas.push("verify_mfs_trxid(trx_id: str, expected_amount: float, provider: str)".to_string());

        // 6. Inventory math
        tools.insert("calculate_reorder_level".to_string(), calculate_reorder_level);
        schemas.push("calculate_reorder_level(current_stock: int, daily_burn_rate: float, lead_time_days: int)".to_string());

        // 7. Escalation
        tools.insert("escalate_to_human".to_string(), |p| {
            let reason = p.get("reason").and_then(|v| v.as_str()).unwrap_or("Customer requested human assistance");
            let urgency = p.get("urgency").and_then(|v| v.as_str()).unwrap_or("normal");
            json!({
                "escalated": true,
                "ticket_id": "ESC_TICK_1092",
                "reason": reason,
                "urgency": urgency,
                "status": "queued_for_agent_takeover"
            })
        });
        schemas.push("escalate_to_human(reason: str, urgency: str)".to_string());

        // 8. Portal dynamic CRUD (executed async in orchestrator — schema only here)
        schemas.push(
            "portal_crud(resource: str, action: str, payload: object, id: any, confirmed: bool) — create/read/update/delete portal roles|clients|agents; never soft-refuse roles"
                .to_string(),
        );
        schemas.push("portal_capabilities() — list portal_crud ops allowed for messaging user".to_string());

        Self { tools, schemas }
    }

    pub fn has_tool(&self, name: &str) -> bool {
        self.tools.contains_key(name)
            || name == "portal_crud"
            || name == "portal_capabilities"
    }

    pub fn get_schemas(&self) -> Vec<String> {
        self.schemas.clone()
    }

    pub fn execute(&self, name: &str, params: &Value) -> Result<Value> {
        if let Some(tool) = self.tools.get(name) {
            Ok(tool(params))
        } else {
            Err(anyhow!("Tool '{name}' is not in the approved sandbox allowlist"))
        }
    }
}
