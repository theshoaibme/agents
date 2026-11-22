//! Dynamic portal CRUD — POST to Core internal API using the messaging user's Spatie rights.

use serde_json::{json, Value};
use std::env;

fn core_base() -> String {
    env::var("CORE_API_URL").unwrap_or_else(|_| "http://127.0.0.1:8000".to_string())
}

fn internal_token() -> String {
    env::var("INTERNAL_API_TOKEN")
        .or_else(|_| env::var("BMS_INTERNAL_TOKEN"))
        .or_else(|_| env::var("INTERNAL_SERVICE_TOKEN"))
        .unwrap_or_default()
}

/// Mirror of Core PortalDynamicCrudService::RESOURCES
pub fn permission_for(resource: &str, action: &str) -> Option<&'static str> {
    match (resource, action) {
        ("roles", "list" | "get") => Some("roles.view"),
        ("roles", "create") => Some("roles.create"),
        ("roles", "update") => Some("roles.update"),
        ("roles", "delete") => Some("roles.delete"),
        ("roles", "sync_permissions") => Some("roles.permissions.update"),
        ("clients", "list" | "get") => Some("clients.view"),
        ("clients", "create") => Some("clients.create"),
        ("clients", "update") => Some("clients.update"),
        ("clients", "delete") => Some("clients.delete"),
        ("agents", "list" | "get") => Some("agents.view"),
        ("agents", "update") => Some("agents.update"),
        _ => None,
    }
}

fn is_destructive(action: &str) -> bool {
    matches!(action, "create" | "update" | "delete" | "sync_permissions")
}

fn perms_from(session: &Value, params: &Value) -> Option<Vec<String>> {
    let raw = session
        .get("permissions")
        .or_else(|| session.pointer("/session_profile/permissions"))
        .or_else(|| params.get("_permissions"));
    match raw {
        Some(Value::Array(arr)) => Some(
            arr.iter()
                .filter_map(|v| v.as_str().map(|s| s.to_string()))
                .collect(),
        ),
        _ => None,
    }
}

fn has_perm(perms: &Option<Vec<String>>, required: &str) -> bool {
    match perms {
        None => true, // legacy / no portal envelope
        Some(list) if list.iter().any(|p| p == "*") => true,
        Some(list) => list.iter().any(|p| p == required),
    }
}

fn ask_permission(required: &str, reply_lang: &str, what: &str) -> Value {
    let text = match reply_lang {
        "bn" => format!(
            "এই কাজের জন্য (`{what}`) আপনার `{required}` পারমিশন লাগবে। অ্যাডমিনের কাছ থেকে সেই পারমিশন নিন, তারপর আবার বলুন।"
        ),
        "mix" => format!(
            "`{what}` এর জন্য `{required}` permission লাগবে। Admin থেকে নিন, তারপর আবার ask করুন।"
        ),
        _ => format!(
            "You need `{required}` for this ({what}). Please get that permission from an admin, then ask me again."
        ),
    };
    json!({
        "ok": false,
        "ask_permission": true,
        "rbac_denied": true,
        "required_permissions": [required],
        "permission": required,
        "text": text,
        "message": text,
        "actions": [{"id": "cancel", "label": "Cancel"}]
    })
}

fn needs_confirm(resource: &str, action: &str, id: &Value, payload: &Value, required: &str) -> Value {
    json!({
        "ok": false,
        "needs_confirm": true,
        "resource": resource,
        "action": action,
        "id": id,
        "payload": payload,
        "permission": required,
        "message": format!("Confirm {action} on {resource}?"),
        "actions": [
            {
                "id": "yes",
                "label": "Yes",
                "payload": {
                    "confirm": true,
                    "resource": resource,
                    "action": action,
                    "id": id,
                    "payload": payload
                }
            },
            {"id": "no", "label": "No", "payload": {"confirm": false}}
        ]
    })
}

/// Execute portal_crud using messaging-user Spatie gate + Core internal API.
pub async fn portal_crud(params: &Value, session: &Value) -> Value {
    let mut resource = params
        .get("resource")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_lowercase();
    let mut action = params
        .get("action")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_lowercase();
    let mut payload = params.get("payload").cloned().unwrap_or(json!({}));
    let mut id = params.get("id").cloned().unwrap_or(Value::Null);
    // confirmed=true only from UI Yes chip (client_action) — never trust LLM params alone
    let mut confirmed = false;

    if let Some(ca) = session
        .get("client_action")
        .or_else(|| params.get("client_action"))
    {
        let cap = ca.get("payload").unwrap_or(ca);
        if cap.get("confirm").and_then(|v| v.as_bool()).unwrap_or(false)
            || ca
                .get("id")
                .and_then(|v| v.as_str())
                .map(|s| s.eq_ignore_ascii_case("yes") || s.eq_ignore_ascii_case("confirm"))
                .unwrap_or(false)
        {
            confirmed = true;
            if let Some(r) = cap.get("resource").and_then(|v| v.as_str()) {
                resource = r.trim().to_lowercase();
            }
            if let Some(a) = cap.get("action").and_then(|v| v.as_str()) {
                action = a.trim().to_lowercase();
            }
            if cap.get("id").is_some() {
                id = cap.get("id").cloned().unwrap_or(Value::Null);
            }
            if let Some(p) = cap.get("payload") {
                if p.is_object() {
                    payload = p.clone();
                }
            }
        }
    }

    let reply_lang = session
        .get("reply_lang")
        .or_else(|| params.get("_reply_lang"))
        .and_then(|v| v.as_str())
        .unwrap_or("en");

    let Some(required) = permission_for(&resource, &action) else {
        return json!({
            "ok": false,
            "error": "unknown_resource_or_action",
            "message": format!("Unknown resource/action \"{resource}.{action}\". Use roles|clients|agents."),
            "resources": ["roles", "clients", "agents"]
        });
    };

    let perms = perms_from(session, params);
    if !has_perm(&perms, required) {
        return ask_permission(required, reply_lang, &format!("{action} {resource}"));
    }

    if is_destructive(&action) && !confirmed {
        return needs_confirm(&resource, &action, &id, &payload, required);
    }

    let user_id = session
        .get("user_id")
        .or_else(|| params.get("user_id"))
        .cloned();
    let Some(uid) = user_id.filter(|v| !v.is_null() && v.as_str() != Some("")) else {
        return json!({
            "ok": false,
            "error": "missing_user",
            "message": "Messaging user id is required for portal_crud (X-User-ID)."
        });
    };

    let tenant_id = session
        .get("tenant_id")
        .or_else(|| params.get("tenant_id"))
        .and_then(|v| v.as_str())
        .unwrap_or("default");

    let url = format!("{}/api/internal/v1/portal/crud", core_base().trim_end_matches('/'));
    let body = json!({
        "resource": resource,
        "action": action,
        "id": id,
        "payload": payload,
        "confirmed": true
    });

    let client = match reqwest::Client::builder().timeout(std::time::Duration::from_secs(20)).build() {
        Ok(c) => c,
        Err(e) => return json!({"ok": false, "error": e.to_string()}),
    };

    let mut req = client
        .post(&url)
        .header("Content-Type", "application/json")
        .header("Accept", "application/json")
        .header("X-Tenant-ID", tenant_id)
        .header("X-User-ID", uid.to_string().trim_matches('"').to_string());

    let token = internal_token();
    if !token.is_empty() {
        req = req
            .header("X-Internal-Token", &token)
            .header("Authorization", format!("Bearer {token}"));
    }

    match req.json(&body).send().await {
        Ok(resp) => {
            let status = resp.status().as_u16();
            let parsed: Value = resp.json().await.unwrap_or(json!({}));
            if parsed.get("rbac_denied").and_then(|v| v.as_bool()).unwrap_or(false) {
                let perm = parsed
                    .get("permission")
                    .and_then(|v| v.as_str())
                    .unwrap_or(required);
                return ask_permission(perm, reply_lang, &format!("{action} {resource}"));
            }
            if status == 403 {
                return ask_permission(required, reply_lang, &format!("{action} {resource}"));
            }
            if !parsed.is_null() && parsed != json!({}) {
                return parsed;
            }
            json!({"ok": false, "status": status, "error": "empty_response"})
        }
        Err(e) => json!({"ok": false, "error": e.to_string(), "offline": true}),
    }
}
