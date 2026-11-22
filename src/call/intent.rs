use super::context::CallContext;
use once_cell::sync::Lazy;
use regex::Regex;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CallIntent {
    Confirm,
    Cancel,
    Reschedule,
    FaqWhen,
    FaqFee,
    Callback,
    Escalate,
    Ambiguous,
}

#[derive(Clone, Debug)]
pub struct IntentResult {
    pub intent: CallIntent,
    pub disposition_hint: Option<&'static str>,
    pub used_llm: bool,
    pub reply: String,
}

static RE_CONFIRM: Lazy<Regex> = Lazy::new(|| {
    Regex::new(
        r"(?i)\b(yes|yeah|yep|ok|okay|sure|confirm|ha+|haan|হ্যাঁ|হা|জি|thik|ঠিক|pathiye|পাঠিয়ে|dispatch|ship\s*it)\b",
    )
    .expect("confirm re")
});
static RE_CANCEL: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\b(cancel|na+|no\b|nah|না|বাতিল|cancel\s*kore|don't\s*want)\b")
        .expect("cancel re")
});
static RE_RESCHEDULE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\b(reschedule|later|pore|পরে|আরেকদিন|another\s*day|kal\s*pathabo)\b")
        .expect("reschedule re")
});
static RE_WHEN: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\b(kobe|কবে|when|delivery\s*time|kotodin|কতদিন|eta)\b").expect("when re")
});
static RE_FEE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\b(charge|fee|delivery\s*cost|কত\s*টাকা|koto|delivery\s*koto)\b")
        .expect("fee re")
});
static RE_CALLBACK: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\b(call\s*(me\s*)?back|callback|pore\s*call|পরে\s*কল|busy\s*now)\b")
        .expect("callback re")
});
static RE_ESCALATE: Lazy<Regex> = Lazy::new(|| {
    Regex::new(r"(?i)\b(human|agent|manager|senior|মানুষ|কথা\s*বলব|complaint|অভিযোগ)\b")
        .expect("escalate re")
});

pub fn classify_intent(utterance: &str) -> CallIntent {
    let t = utterance.trim();
    if t.is_empty() {
        return CallIntent::Ambiguous;
    }
    // Priority: cancel / escalate before soft confirm
    if RE_CANCEL.is_match(t) && !RE_CONFIRM.is_match(t) {
        return CallIntent::Cancel;
    }
    if RE_CANCEL.is_match(t) && RE_CONFIRM.is_match(t) {
        // "na cancel" style — cancel wins if cancel words stronger
        if t.to_lowercase().contains("cancel") || t.contains("না") || t.contains("বাতিল") {
            return CallIntent::Cancel;
        }
    }
    if RE_ESCALATE.is_match(t) {
        return CallIntent::Escalate;
    }
    if RE_RESCHEDULE.is_match(t) {
        return CallIntent::Reschedule;
    }
    if RE_FEE.is_match(t) {
        return CallIntent::FaqFee;
    }
    if RE_WHEN.is_match(t) {
        return CallIntent::FaqWhen;
    }
    if RE_CALLBACK.is_match(t) {
        return CallIntent::Callback;
    }
    if RE_CONFIRM.is_match(t) {
        return CallIntent::Confirm;
    }
    CallIntent::Ambiguous
}

fn use_bn(ctx: &CallContext, utterance: &str) -> bool {
    if ctx.language == "en" {
        return false;
    }
    if ctx.language == "bn" {
        return true;
    }
    // mix: Bengali script or common Banglish markers → bn reply
    let lower = utterance.to_lowercase();
    utterance.chars().any(|c| ('\u{0980}'..='\u{09FF}').contains(&c))
        || lower.contains("kobe")
        || lower.contains("haa")
        || lower.contains("thik")
        || lower.contains("pathiye")
        || lower.contains("dhonnobad")
}

fn fill(template: &str, ctx: &CallContext) -> String {
    template
        .replace("{{merchant_name}}", &ctx.merchant_name)
        .replace("{{customer_name}}", &ctx.customer_name)
        .replace("{{order_id}}", &ctx.order_id)
        .replace("{{amount}}", &ctx.amount_str())
        .replace("{{currency}}", &ctx.currency)
        .replace("{{address}}", &ctx.address)
        .replace("{{delivery_fee}}", &ctx.delivery_fee_str())
}

/// Scripted reply for known intents — no LLM.
pub fn scripted_reply(intent: CallIntent, ctx: &CallContext, utterance: &str) -> Option<IntentResult> {
    let bn = use_bn(ctx, utterance) || ctx.language != "en";
    let (reply, disposition) = match intent {
        CallIntent::Confirm => (
            if bn {
                fill(
                    "Onek dhonnobad! Order {{order_id}} confirm kore dilam. Total {{amount}} {{currency}}, address {{address}}.",
                    ctx,
                )
            } else {
                fill(
                    "Thanks — order {{order_id}} confirmed. Total {{amount}} {{currency}} to {{address}}.",
                    ctx,
                )
            },
            Some("confirmed"),
        ),
        CallIntent::Cancel => (
            if bn {
                fill("Thik ache, order {{order_id}} cancel kore dilam.", ctx)
            } else {
                fill("Okay, I've cancelled order {{order_id}}.", ctx)
            },
            Some("cancelled"),
        ),
        CallIntent::Reschedule => (
            if bn {
                "Accha, delivery ta reschedule kore rakhchi. Amra abar contact korbo.".to_string()
            } else {
                "Sure, we'll reschedule delivery and call you back.".to_string()
            },
            Some("rescheduled"),
        ),
        CallIntent::FaqWhen => (
            if bn {
                "Dhaka r moddhe usually 24–48 hours. Confirm kore pathiye dibo?".to_string()
            } else {
                "Inside Dhaka usually 24–48 hours. Shall I confirm and dispatch?".to_string()
            },
            None,
        ),
        CallIntent::FaqFee => (
            if bn {
                fill(
                    "Delivery charge {{delivery_fee}} {{currency}}. Confirm kore dibo?",
                    ctx,
                )
            } else {
                fill(
                    "Delivery is {{delivery_fee}} {{currency}}. Shall I confirm?",
                    ctx,
                )
            },
            None,
        ),
        CallIntent::Callback => (
            if bn {
                "Thik ache, pore abar call korbo.".to_string()
            } else {
                "Okay, we'll call you back later.".to_string()
            },
            Some("callback"),
        ),
        CallIntent::Escalate => (
            if bn {
                "Ektu hold korun, ami senior ke diye dicchi.".to_string()
            } else {
                "One moment — I'll connect you to a senior.".to_string()
            },
            Some("escalated"),
        ),
        CallIntent::Ambiguous => return None,
    };

    Some(IntentResult {
        intent,
        disposition_hint: disposition,
        used_llm: false,
        reply,
    })
}

pub fn resolve_turn(utterance: &str, ctx: &CallContext) -> IntentResult {
    let intent = classify_intent(utterance);
    if let Some(r) = scripted_reply(intent, ctx, utterance) {
        return r;
    }
    // Ambiguous — caller should route to LLM; provide stub edge reply for offline tests
    IntentResult {
        intent: CallIntent::Ambiguous,
        disposition_hint: None,
        used_llm: true,
        reply: String::new(), // filled by sim edge path
    }
}

pub fn opening_line(ctx: &CallContext) -> String {
    let bn = ctx.language != "en";
    if bn {
        fill(
            "Assalamu Alaikum, {{merchant_name}} theke bolchhilam. {{customer_name}} bolchen ki?",
            ctx,
        )
    } else {
        fill(
            "Hello, calling from {{merchant_name}}. Is this {{customer_name}}?",
            ctx,
        )
    }
}
