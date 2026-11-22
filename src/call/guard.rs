use chrono::{Local, Timelike};

pub struct TelephonyGuard;

impl TelephonyGuard {
    pub fn is_dnc_suppressed(phone: &str, dnc_list: &[&str]) -> bool {
        let clean = phone.trim().replace([' ', '-', '+'], "");
        dnc_list.iter().any(|d| {
            let clean_d = d.trim().replace([' ', '-', '+'], "");
            clean == clean_d
        })
    }

    pub fn is_within_calling_window(now_hour: u32, now_minute: u32) -> bool {
        let current_minutes = now_hour * 60 + now_minute;
        let start_minutes = 9 * 60; // 09:00 AM
        let end_minutes = 20 * 60 + 30; // 08:30 PM

        current_minutes >= start_minutes && current_minutes <= end_minutes
    }

    pub fn is_current_time_allowed() -> bool {
        let now = Local::now();
        Self::is_within_calling_window(now.hour(), now.minute())
    }

    pub fn can_make_outbound_call(phone: &str, dnc_list: &[&str]) -> Result<(), String> {
        Self::can_make_outbound_call_opts(phone, dnc_list, false)
    }

    /// When `sim_bypass_window` is true (local CallSim overnight tests), skip time window only.
    /// DNC still applies unless caller uses a non-DNC test number.
    pub fn can_make_outbound_call_opts(
        phone: &str,
        dnc_list: &[&str],
        sim_bypass_window: bool,
    ) -> Result<(), String> {
        if Self::is_dnc_suppressed(phone, dnc_list) {
            return Err(
                "Number is registered in the Do-Not-Call (DNC) suppression registry.".to_string(),
            );
        }

        if !sim_bypass_window && !Self::is_current_time_allowed() {
            return Err(
                "Outbound call blocked by telephony safety guardrails: Outside allowable calling window (09:00 AM – 08:30 PM local time)."
                    .to_string(),
            );
        }

        Ok(())
    }
}
