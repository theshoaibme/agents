//! Detect create-client slot fills so we call portal_crud without LLM stall.

use regex::Regex;
use serde_json::{json, Value};
use once_cell::sync::Lazy;

static EMAIL_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b").expect("email re"));
static PHONE_RE: Lazy<Regex> =
    Lazy::new(|| Regex::new(r"(?i)(?:\+?88)?01[3-9]\d{8}|\+?\d{10,15}").expect("phone re"));

fn recent_blob(session: &Value) -> String {
    let arr = session
        .get("recent_chat")
        .or_else(|| session.pointer("/session_profile/recent_chat"))
        .and_then(|v| v.as_array());
    let Some(arr) = arr else {
        return String::new();
    };
    arr.iter()
        .filter_map(|row| {
            row.get("content")
                .or_else(|| row.get("text"))
                .and_then(|v| v.as_str())
        })
        .collect::<Vec<_>>()
        .join("\n")
}

pub fn create_client_intent(session: &Value, user_input: &str) -> bool {
    let blob = format!("{}\n{}", recent_blob(session), user_input).to_lowercase();
    // tolerate common typos: crete/clinet
    let normalized = blob.replace("crete", "create").replace("clinet", "client");
    let needles = [
        "create the profile",
        "create a profile",
        "create client",
        "create a client",
        "create new client",
        "new client",
        "client profile",
        "client’s name",
        "client's name",
        "share the client",
        "নতুন ক্লায়েন্ট",
        "ক্লায়েন্ট তৈরি",
        "প্রোফাইল তৈরি",
    ];
    needles.iter().any(|n| normalized.contains(n) || blob.contains(n))
}

/// Fixed ask when user wants create-client but has not sent name/email yet (no LLM).
pub fn ask_for_client_slots_message(reply_lang: &str) -> String {
    match reply_lang {
        "bn" => "ঠিক আছে — ক্লায়েন্টের নাম এবং ইমেইল বা ফোন নম্বর দিন, প্রোফাইল তৈরি করব।".into(),
        "mix" => "Okay — client এর name আর email বা phone দিন, profile create করব।".into(),
        _ => "Sure — please share the client's name and email address or phone number so I can create the profile.".into(),
    }
}

/// Extract {name, email?, phone?} from a short user line like "ABC and email abc@bms.com".
pub fn extract_client_slots(user_input: &str) -> Option<Value> {
    let email = EMAIL_RE
        .find(user_input)
        .map(|m| m.as_str().to_lowercase());
    let phone = PHONE_RE.find(user_input).map(|m| {
        let digits: String = m.as_str().chars().filter(|c| c.is_ascii_digit() || *c == '+').collect();
        digits
    });

    if email.is_none() && phone.is_none() {
        return None;
    }

    let mut name_src = user_input.to_string();
    if let Some(ref e) = email {
        name_src = name_src.replace(e, " ");
        // also wipe original case match
        if let Some(m) = EMAIL_RE.find(user_input) {
            name_src = name_src.replace(m.as_str(), " ");
        }
    }
    if let Some(m) = PHONE_RE.find(user_input) {
        name_src = name_src.replace(m.as_str(), " ");
    }
    for noise in [
        "email", "emaile", "mail", "phone", "number", "contact", "and", "with", "is", ":",
        "-", ",",
    ] {
        let re = Regex::new(&format!(r"(?i)\b{}\b", regex::escape(noise))).ok();
        if let Some(re) = re {
            name_src = re.replace_all(&name_src, " ").to_string();
        }
    }
    let name = name_src
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .trim()
        .to_string();
    if name.len() < 2 || name.len() > 80 {
        return None;
    }

    let mut payload = json!({ "name": name });
    if let Some(e) = email {
        payload["email"] = json!(e);
    }
    if let Some(p) = phone {
        payload["phone"] = json!(p);
    }
    // Core create expects phone; placeholder when only email given
    if payload.get("phone").is_none() {
        payload["phone"] = json!("00000000000");
    }
    if payload.get("email").is_none() {
        payload["email"] = json!(format!(
            "{}@placeholder.local",
            name.to_lowercase().replace(' ', ".")
        ));
    }

    Some(payload)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn extracts_abc_email() {
        let p = extract_client_slots("ABC and emaile abc@bms.com").expect("slots");
        assert_eq!(p["name"], "ABC");
        assert_eq!(p["email"], "abc@bms.com");
    }

    #[test]
    fn intent_from_recent() {
        let session = json!({
            "recent_chat": [
                {"role": "assistant", "content": "Sure—please share the client's name and email so I can create the profile."}
            ]
        });
        assert!(create_client_intent(&session, "ABC and email abc@bms.com"));
        assert!(!create_client_intent(&json!({}), "hello"));
    }
}
