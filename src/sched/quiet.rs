use chrono::{Local, Timelike};

pub struct QuietHours;

impl QuietHours {
    pub fn is_quiet_period(hour: u32) -> bool {
        // Quiet hours: 10:00 PM (22:00) to 08:00 AM (08:00)
        hour >= 22 || hour < 8
    }

    pub fn should_suppress_outbound() -> bool {
        let now = Local::now();
        Self::is_quiet_period(now.hour())
    }
}
