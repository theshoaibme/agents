use serde_json::{json, Value};

pub struct FacebookMessenger;

impl FacebookMessenger {
    pub fn build_send_payload(recipient_id: &str, message_text: &str) -> Value {
        json!({
            "recipient": {
                "id": recipient_id
            },
            "messaging_type": "RESPONSE",
            "message": {
                "text": message_text
            }
        })
    }

    pub fn build_quick_replies_payload(
        recipient_id: &str,
        text: &str,
        options: &[(&str, &str)],
    ) -> Value {
        let quick_replies: Vec<Value> = options
            .iter()
            .map(|(title, payload)| {
                json!({
                    "content_type": "text",
                    "title": title,
                    "payload": payload
                })
            })
            .collect();

        json!({
            "recipient": {
                "id": recipient_id
            },
            "messaging_type": "RESPONSE",
            "message": {
                "text": text,
                "quick_replies": quick_replies
            }
        })
    }

    pub fn build_human_handover_payload(recipient_id: &str, metadata: &str) -> Value {
        // Facebook Handover Protocol: pass thread control to Page Inbox (App ID 263902037430900)
        json!({
            "recipient": {
                "id": recipient_id
            },
            "target_app_id": 263902037430900i64,
            "metadata": metadata
        })
    }
}
