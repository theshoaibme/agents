use regex::Regex;

pub struct PriceGuard;

impl PriceGuard {
    pub fn verify_price_consistency(generated_text: &str, authorized_price: Option<f64>) -> bool {
        let auth_price = match authorized_price {
            Some(p) => p,
            None => return true,
        };

        if let Ok(re) = Regex::new(r"(\d+(?:\.\d{1,2})?)\s*(?:BDT|Tk|Taka|টাকা)") {
            for cap in re.captures_iter(generated_text) {
                if let Some(val_match) = cap.get(1) {
                    if let Ok(num) = val_match.as_str().parse::<f64>() {
                        if (num - auth_price).abs() > 0.05 {
                            return false;
                        }
                    }
                }
            }
        }

        true
    }
}
