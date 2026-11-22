//! Stash portal_crud needs_confirm payloads so typed "yes" can confirm without UI chips.

use once_cell::sync::Lazy;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};

const TTL: Duration = Duration::from_secs(10 * 60);

#[derive(Clone, Debug)]
pub struct PendingConfirm {
    pub resource: String,
    pub action: String,
    pub id: Value,
    pub payload: Value,
    pub permission: Option<String>,
    pub stored_at: Instant,
}

static STORE: Lazy<Mutex<HashMap<String, PendingConfirm>>> =
    Lazy::new(|| Mutex::new(HashMap::new()));

fn purge_expired(map: &mut HashMap<String, PendingConfirm>) {
    let now = Instant::now();
    map.retain(|_, v| now.duration_since(v.stored_at) < TTL);
}

/// True when user text is a short affirmative (yes / ok / হ্যাঁ / …).
pub fn is_affirmative(text: &str) -> bool {
    let t = text.trim().to_lowercase();
    if t.is_empty() || t.len() > 48 {
        return false;
    }
    matches!(
        t.as_str(),
        "yes"
            | "y"
            | "ok"
            | "okay"
            | "confirm"
            | "confirmed"
            | "sure"
            | "do it"
            | "go ahead"
            | "হ্যাঁ"
            | "হ্যা"
            | "হা"
            | "ঠিক আছে"
            | "ঠিকআছে"
            | "করে দাও"
            | "করেদাও"
            | "অকে"
            | "ওকে"
    ) || t == "yes."
        || t.starts_with("yes ")
        || t.starts_with("ok ")
}

pub fn put(session_id: &str, tool_res: &Value) {
    if session_id.is_empty() {
        return;
    }
    let resource = tool_res
        .get("resource")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();
    let action = tool_res
        .get("action")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();
    if resource.is_empty() || action.is_empty() {
        return;
    }
    let entry = PendingConfirm {
        resource,
        action,
        id: tool_res.get("id").cloned().unwrap_or(Value::Null),
        payload: tool_res
            .get("payload")
            .cloned()
            .unwrap_or_else(|| json!({})),
        permission: tool_res
            .get("permission")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string()),
        stored_at: Instant::now(),
    };
    let mut map = STORE.lock().expect("pending_confirm lock");
    purge_expired(&mut map);
    map.insert(session_id.to_string(), entry);
}

pub fn take(session_id: &str) -> Option<PendingConfirm> {
    if session_id.is_empty() {
        return None;
    }
    let mut map = STORE.lock().expect("pending_confirm lock");
    purge_expired(&mut map);
    map.remove(session_id)
}

pub fn peek(session_id: &str) -> Option<PendingConfirm> {
    if session_id.is_empty() {
        return None;
    }
    let mut map = STORE.lock().expect("pending_confirm lock");
    purge_expired(&mut map);
    map.get(session_id).cloned()
}

pub fn clear(session_id: &str) {
    if session_id.is_empty() {
        return;
    }
    let mut map = STORE.lock().expect("pending_confirm lock");
    map.remove(session_id);
}

/// Build a client_action-shaped value portal_crud understands.
pub fn as_client_action(pending: &PendingConfirm) -> Value {
    json!({
        "id": "yes",
        "label": "Yes",
        "payload": {
            "confirm": true,
            "resource": pending.resource,
            "action": pending.action,
            "id": pending.id,
            "payload": pending.payload,
        }
    })
}

/// Format recent_chat array (role/content objects or loose rows) for the LLM.
pub fn format_recent_chat(session: &Value) -> String {
    let arr = session
        .get("recent_chat")
        .or_else(|| session.pointer("/session_profile/recent_chat"))
        .and_then(|v| v.as_array());
    let Some(arr) = arr else {
        return String::new();
    };
    let mut lines = Vec::new();
    for row in arr.iter().rev().take(8).collect::<Vec<_>>().into_iter().rev() {
        let role = row
            .get("role")
            .and_then(|v| v.as_str())
            .unwrap_or("user");
        let content = row
            .get("content")
            .or_else(|| row.get("text"))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim();
        if content.is_empty() {
            continue;
        }
        let clipped: String = content.chars().take(400).collect();
        lines.push(format!("{role}: {clipped}"));
    }
    if lines.is_empty() {
        String::new()
    } else {
        format!("[recent_chat]\n{}\n[/recent_chat]", lines.join("\n"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn affirmative_detects_yes_and_bangla() {
        assert!(is_affirmative("yes"));
        assert!(is_affirmative("  OK "));
        assert!(is_affirmative("হ্যাঁ"));
        assert!(!is_affirmative("create a client named bob"));
        assert!(!is_affirmative(""));
    }

    #[test]
    fn put_take_roundtrip() {
        let sid = "test:pending:1";
        clear(sid);
        put(
            sid,
            &json!({
                "needs_confirm": true,
                "resource": "clients",
                "action": "create",
                "id": null,
                "payload": {"name": "ABC", "email": "abc@bms.com"},
                "permission": "clients.create",
            }),
        );
        let p = take(sid).expect("pending");
        assert_eq!(p.resource, "clients");
        assert_eq!(p.action, "create");
        assert!(take(sid).is_none());
    }
}
