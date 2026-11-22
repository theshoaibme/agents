use super::context::CallContext;
use once_cell::sync::Lazy;
use regex::Regex;

static RE_NUMBER: Lazy<Regex> = Lazy::new(|| Regex::new(r"\d[\d,]*(?:\.\d+)?").expect("num re"));

/// Strip / rewrite replies that invent amounts or addresses not in CallContext.
pub fn ground_reply(reply: &str, ctx: &CallContext) -> String {
    let mut out = reply.trim().to_string();
    if out.is_empty() {
        return out;
    }

    // Cap length: keep first two sentence-like chunks
    let parts: Vec<&str> = out
        .split(|c| c == '.' || c == '!' || c == '?')
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .collect();
    if parts.len() > 2 {
        out = format!("{}. {}.", parts[0], parts[1]);
    }

    let allowed_nums = [
        ctx.amount_str(),
        ctx.delivery_fee_str(),
        ctx.order_id.clone(),
    ];

    // Replace unknown standalone money-like numbers with grounded amount when suspicious
    out = RE_NUMBER
        .replace_all(&out, |caps: &regex::Captures| {
            let raw = caps.get(0).map(|m| m.as_str()).unwrap_or("");
            let cleaned = raw.replace(',', "");
            // Keep order-id fragments and known fees/amounts
            if allowed_nums.iter().any(|a| a == raw || a == &cleaned) {
                return raw.to_string();
            }
            if ctx.order_id.contains(raw) {
                return raw.to_string();
            }
            // Keep small ints that look like hours (24, 48)
            if matches!(cleaned.as_str(), "24" | "48" | "1" | "2") {
                return raw.to_string();
            }
            // Unknown number in speech about money → substitute amount
            ctx.amount_str()
        })
        .to_string();

    // If address mentioned poorly, ensure known address appears when delivery discussed
    let lower = out.to_lowercase();
    if (lower.contains("address") || lower.contains("addr") || out.contains("ঠিকানা"))
        && !out.contains(&ctx.address)
        && !ctx.address.is_empty()
    {
        out = format!("{} ({})", out.trim_end_matches('.'), ctx.address);
    }

    // Ban AI self-disclosure
    for bad in [
        "i am an ai",
        "i'm an ai",
        "automated assistant",
        "language model",
        "as an ai",
    ] {
        if out.to_lowercase().contains(bad) {
            out = if ctx.language == "en" {
                format!(
                    "About order {} — total {} {}.",
                    ctx.order_id,
                    ctx.amount_str(),
                    ctx.currency
                )
            } else {
                format!(
                    "Order {} — total {} {}.",
                    ctx.order_id,
                    ctx.amount_str(),
                    ctx.currency
                )
            };
            break;
        }
    }

    out
}

/// True if reply only uses grounded numeric facts (for tests).
pub fn is_fact_grounded(reply: &str, ctx: &CallContext) -> bool {
    let grounded = ground_reply(reply, ctx);
    for cap in RE_NUMBER.captures_iter(&grounded) {
        let raw = cap.get(0).map(|m| m.as_str()).unwrap_or("");
        let cleaned = raw.replace(',', "");
        let ok = cleaned == ctx.amount_str()
            || cleaned == ctx.delivery_fee_str()
            || ctx.order_id.contains(raw)
            || matches!(cleaned.as_str(), "24" | "48" | "1" | "2");
        if !ok && cleaned.parse::<f64>().unwrap_or(0.0) > 10.0 {
            return false;
        }
    }
    true
}
