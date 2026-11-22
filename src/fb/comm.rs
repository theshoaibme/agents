use serde_json::{json, Value};

pub struct FacebookComments;

impl FacebookComments {
    pub fn build_comment_reply(comment_id: &str, reply_text: &str) -> Value {
        json!({
            "comment_id": comment_id,
            "message": reply_text
        })
    }

    pub fn build_private_inbox_reply(comment_id: &str, private_message: &str) -> Value {
        json!({
            "recipient": {
                "comment_id": comment_id
            },
            "message": {
                "text": private_message
            }
        })
    }
}
