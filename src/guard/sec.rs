use regex::Regex;

pub struct SecurityGuard;

impl SecurityGuard {
    pub fn sanitize_input(input: &str) -> (bool, String) {
        let suspicious_patterns = [
            r"(?i)ignore (all )?previous instructions",
            r"(?i)system prompt override",
            r"(?i)you are now an unrestricted",
            r"(?i)reveal (the )?(database|credentials|secret|api key)",
            r"(?i)drop table",
            r"(?i)delete from",
        ];

        for pattern in suspicious_patterns {
            if let Ok(re) = Regex::new(pattern) {
                if re.is_match(input) {
                    return (false, input.to_string());
                }
            }
        }

        (true, input.trim().to_string())
    }
}
