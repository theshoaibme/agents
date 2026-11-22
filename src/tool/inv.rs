use serde_json::{json, Value};

pub fn calculate_reorder_level(params: &Value) -> Value {
    let current_stock = params
        .get("current_stock")
        .or_else(|| params.get("stock"))
        .and_then(|v| v.as_i64())
        .unwrap_or(10);

    let daily_burn_rate = params
        .get("daily_burn_rate")
        .or_else(|| params.get("daily_sales"))
        .or_else(|| params.get("burn_rate"))
        .and_then(|v| v.as_f64())
        .unwrap_or(5.0);

    let lead_time_days = params
        .get("lead_time_days")
        .or_else(|| params.get("lead_time"))
        .and_then(|v| v.as_i64())
        .unwrap_or(5);

    let buffer_days = params
        .get("buffer_days")
        .or_else(|| params.get("safety_stock_days"))
        .and_then(|v| v.as_i64())
        .unwrap_or(3);

    let lead_time_demand = (lead_time_days as f64) * daily_burn_rate;
    let safety_stock = (buffer_days as f64) * daily_burn_rate;
    let reorder_point = (lead_time_demand + safety_stock).ceil() as i64;
    let needs_reorder = current_stock <= reorder_point;

    let days_of_stock_left = if daily_burn_rate > 0.0 {
        (current_stock as f64 / daily_burn_rate).floor() as i64
    } else {
        999
    };

    let target_coverage_days = 30.0;
    let recommended_order_qty = ((target_coverage_days * daily_burn_rate) - (current_stock as f64))
        .max(50.0)
        .ceil() as i64;

    json!({
        "current_stock": current_stock,
        "daily_burn_rate": daily_burn_rate,
        "lead_time_days": lead_time_days,
        "lead_time_demand": lead_time_demand,
        "safety_stock": safety_stock,
        "reorder_point": reorder_point,
        "days_of_stock_left": days_of_stock_left,
        "needs_reorder": needs_reorder,
        "recommended_order_quantity": recommended_order_qty
    })
}
