use super::quiet::QuietHours;
use serde_json::{json, Value};

pub struct NdrScheduler;

impl NdrScheduler {
    pub fn schedule_courier_ndr_followup(
        tracking_code: &str,
        customer_phone: &str,
        ndr_reason: &str,
    ) -> Value {
        let is_suppressed = QuietHours::should_suppress_outbound();

        json!({
            "automation": "courier_ndr_resolution",
            "tracking_code": tracking_code,
            "customer_phone": customer_phone,
            "ndr_reason": ndr_reason,
            "status": if is_suppressed { "held_for_quiet_hours" } else { "active" },
            "recommended_actions": [
                "Trigger automated WhatsApp location update request",
                "Queue outbound voice confirmation call for tomorrow 11:00 AM"
            ]
        })
    }
}
