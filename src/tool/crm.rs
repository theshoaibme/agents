use serde_json::{json, Value};

pub fn get_customer_crm(params: &Value) -> Value {
    let identifier = params
        .get("phone")
        .or_else(|| params.get("email"))
        .or_else(|| params.get("customer_id"))
        .and_then(|v| v.as_str())
        .unwrap_or("01700000000");

    json!({
        "customer_id": "cust_82918",
        "phone": identifier,
        "name": "Shoaib Ahmed",
        "loyalty_tier": "VIP Gold",
        "total_orders": 7,
        "lifetime_spend_bdt": 18450.00,
        "preferred_payment": "COD",
        "default_shipping_address": "House 12, Road 4, Sector 3, Uttara, Dhaka",
        "last_order_status": "Delivered",
        "notes": "Prefers evening courier delivery."
    })
}
