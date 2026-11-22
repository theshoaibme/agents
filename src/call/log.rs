use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CallRecord {
    pub call_id: String,
    pub customer_phone: String,
    pub direction: String, // outbound | inbound | sim
    pub duration_seconds: u32,
    pub disposition: String, // confirmed, cancelled, no_answer, busy, rescheduled, callback, escalated
    pub transcript: Vec<Value>,
}

pub struct CallLogger;

impl CallLogger {
    pub fn create_record(
        call_id: &str,
        customer_phone: &str,
        duration_s: u32,
        disposition: &str,
        transcript: Vec<Value>,
    ) -> CallRecord {
        Self::create_record_with_direction(
            call_id,
            customer_phone,
            duration_s,
            disposition,
            transcript,
            "outbound",
        )
    }

    pub fn create_record_with_direction(
        call_id: &str,
        customer_phone: &str,
        duration_s: u32,
        disposition: &str,
        transcript: Vec<Value>,
        direction: &str,
    ) -> CallRecord {
        CallRecord {
            call_id: call_id.to_string(),
            customer_phone: customer_phone.to_string(),
            direction: direction.to_string(),
            duration_seconds: duration_s,
            disposition: disposition.to_string(),
            transcript,
        }
    }
}
