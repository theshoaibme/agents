use super::bd_geo::{fee_for, match_district, phone_from_text};
use serde_json::{json, Value};

pub fn get_order_status(params: &Value) -> Value {
    let order_id = params
        .get("order_id")
        .and_then(|v| v.as_str())
        .unwrap_or("UNKNOWN");
    json!({
        "order_id": order_id,
        "status": "processing",
        "payment": "cod_pending",
        "courier": null
    })
}

pub fn parse_bangladesh_address(params: &Value) -> Value {
    let input = params
        .get("raw_address")
        .or_else(|| params.get("address"))
        .or_else(|| params.get("text"))
        .and_then(|v| v.as_str())
        .unwrap_or("");

    let matched = match_district(input);
    let (detected_district, is_inside_dhaka, matched_flag) = match &matched {
        Some(d) => (d.name.clone(), d.inside_dhaka, true),
        None => ("Unknown".to_string(), false, false),
    };
    let contact_phone = phone_from_text(input);
    let delivery_fee = fee_for(&matched);

    json!({
        "raw_input": input,
        "detected_district": detected_district,
        "contact_phone": contact_phone,
        "standardized_address": input.trim(),
        "is_inside_dhaka": is_inside_dhaka,
        "estimated_delivery_fee": delivery_fee,
        "matched": matched_flag
    })
}
