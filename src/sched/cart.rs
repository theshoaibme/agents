use super::quiet::QuietHours;
use serde_json::{json, Value};

pub struct AbandonedCartScheduler;

impl AbandonedCartScheduler {
    pub fn schedule_recovery(cart_id: &str, customer_phone: &str, cart_value_bdt: f64) -> Value {
        let is_suppressed = QuietHours::should_suppress_outbound();

        let execution_status = if is_suppressed {
            "delayed_until_morning_08_00_am"
        } else {
            "scheduled_in_60_minutes"
        };

        json!({
            "automation": "abandoned_cart_recovery",
            "cart_id": cart_id,
            "customer_phone": customer_phone,
            "cart_value_bdt": cart_value_bdt,
            "status": execution_status,
            "sequence_steps": [
                { "delay_minutes": 60, "action": "send_whatsapp_discount_reminder", "coupon": "RECOVER5" },
                { "delay_hours": 24, "action": "send_sms_final_offer", "coupon": "RECOVER10" }
            ]
        })
    }
}
