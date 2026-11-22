use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FastPathDecision {
    pub is_fast: bool,
    pub path: String,
    pub hinted_agent: Option<String>,
    pub max_tokens: u32,
    pub temperature: f32,
    pub reason: String,
}

const FAST_KEYWORDS: &[&str] = &[
    "hi", "hello", "assalamu", "salam", "thanks", "dhonnobad", "ok", "thik",
    "price koto", "dam koto", "hours", "open", "location", "address",
];

const DENY_KEYWORDS: &[&str] = &[
    "refund", "lawsuit", "hack", "analyze stock", "reorder", "campaign", "compare", "why did",
];

const SALES_HINTS: &[&str] = &[
    "price", "dam", "koto", "stock", "available", "ache", "ase", "size", "color", "discount", "offer",
];

const ORDER_HINTS: &[&str] = &[
    "order", "nibo", "kinbo", "buy", "address", "thana", "zilla", "delivery", "parcel", "courier",
];

const PAY_HINTS: &[&str] = &["bkash", "nagad", "rocket", "trxid", "payment", "pay", "cod"];

const LOGISTICS_HINTS: &[&str] = &["track", "tracking", "status", "kothay", "steadfast", "pathao", "redx"];

pub fn evaluate_fast_path(user_text: &str) -> FastPathDecision {
    let trimmed = user_text.trim();
    let lower = trimmed.to_lowercase();

    for deny in DENY_KEYWORDS {
        if lower.contains(deny) {
            return FastPathDecision {
                is_fast: false,
                path: "deep".to_string(),
                hinted_agent: None,
                max_tokens: 2048,
                temperature: 0.3,
                reason: format!("deny_keyword:{deny}"),
            };
        }
    }

    let hinted_agent = score_local_route(&lower);
    let word_count = trimmed.split_whitespace().count();
    let short_enough = trimmed.len() <= 160 && word_count <= 28;
    let fast_hit = FAST_KEYWORDS.iter().any(|k| lower.contains(k));

    if short_enough && fast_hit {
        return FastPathDecision {
            is_fast: true,
            path: "fast".to_string(),
            hinted_agent: hinted_agent.or_else(|| Some("triage".to_string())),
            max_tokens: 256,
            temperature: 0.1,
            reason: "heuristic_fast".to_string(),
        };
    }

    FastPathDecision {
        is_fast: false,
        path: "deep".to_string(),
        hinted_agent,
        max_tokens: 2048,
        temperature: 0.3,
        reason: "default_deep".to_string(),
    }
}

pub fn score_local_route(lower: &str) -> Option<String> {
    let sales_score: usize = SALES_HINTS.iter().filter(|k| lower.contains(**k)).count();
    let order_score: usize = ORDER_HINTS.iter().filter(|k| lower.contains(**k)).count();
    let pay_score: usize = PAY_HINTS.iter().filter(|k| lower.contains(**k)).count();
    let log_score: usize = LOGISTICS_HINTS.iter().filter(|k| lower.contains(**k)).count();

    let best = [
        ("sales", sales_score),
        ("order_address", order_score),
        ("payment", pay_score),
        ("logistics", log_score),
    ]
    .into_iter()
    .max_by_key(|(_, s)| *s);

    match best {
        Some((agent, score)) if score > 0 => Some(agent.to_string()),
        _ => None,
    }
}
