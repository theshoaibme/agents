use serde_json::{json, Value};

pub fn calculate_courier_charge(params: &Value) -> Value {
    let district = params
        .get("district")
        .and_then(|v| v.as_str())
        .unwrap_or("Dhaka");

    let weight_kg = params
        .get("weight_kg")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.5);

    let is_inside_dhaka = district.eq_ignore_ascii_case("dhaka");
    let base_fee = if is_inside_dhaka { 60.0 } else { 120.0 };

    let extra_weight_fee = if weight_kg > 1.0 {
        ((weight_kg - 1.0).ceil()) * 20.0
    } else {
        0.0
    };

    let total_charge = base_fee + extra_weight_fee;

    json!({
        "destination_district": district,
        "is_inside_dhaka": is_inside_dhaka,
        "weight_kg": weight_kg,
        "base_fee_bdt": base_fee,
        "extra_weight_fee_bdt": extra_weight_fee,
        "total_courier_charge_bdt": total_charge,
        "recommended_courier": if is_inside_dhaka { "Pathao Courier" } else { "Steadfast Courier" }
    })
}

pub fn track_consignment(params: &Value) -> Value {
    let tracking_code = params
        .get("tracking_code")
        .or_else(|| params.get("consignment_id"))
        .or_else(|| params.get("id"))
        .and_then(|v| v.as_str())
        .unwrap_or("TRK_DEFAULT");

    let courier = params
        .get("courier")
        .and_then(|v| v.as_str())
        .unwrap_or("steadfast")
        .to_lowercase();

    json!({
        "tracking_code": tracking_code,
        "courier": courier,
        "status": "in_transit",
        "current_hub": "Tejgaon Sorting Hub, Dhaka",
        "destination_hub": "Banani Delivery Hub",
        "rider_assigned": "Karim Ullah (01811223344)",
        "estimated_delivery": "Today by 06:00 PM",
        "cod_amount_due": 1850.00
    })
}
