use super::{
    context::CallContext,
    ground::ground_reply,
    intent::{opening_line, resolve_turn, CallIntent},
    log::{CallLogger, CallRecord},
    pers::CallPersonas,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::{Instant, SystemTime, UNIX_EPOCH};
use tokio::sync::RwLock;

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SimPhase {
    Ringing,
    Active,
    Ended,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TranscriptLine {
    pub role: String, // agent | customer | system
    pub seat: String, // a | b
    pub text: String,
    pub intent: Option<String>,
    pub latency_ms: f64,
    pub used_llm: bool,
}

#[derive(Clone, Debug)]
pub struct CallSimSession {
    pub id: String,
    pub phase: SimPhase,
    pub direction: String, // outbound | inbound | sim
    pub profile_id: String,
    pub persona_mode: String,
    pub context: CallContext,
    pub transcript: Vec<TranscriptLine>,
    pub disposition: Option<String>,
    pub sim_bypass_window: bool,
    pub max_turns: u32,
    pub turn_count: u32,
    pub started_unix: u64,
}

#[derive(Clone, Debug, Deserialize)]
pub struct SimStartRequest {
    pub merchant_name: Option<String>,
    pub customer_phone: Option<String>,
    pub profile_id: Option<String>,
    pub persona_mode: Option<String>,
    pub direction: Option<String>,
    /// Prefetched order/CRM facts (from MCP or fixture)
    pub prefetch: Option<Value>,
    pub sim_bypass_window: Option<bool>,
    pub language: Option<String>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct SimUtterRequest {
    pub seat: Option<String>, // customer side default "b"
    pub text: String,
    /// If true and intent ambiguous, use static edge fallback (no network LLM)
    pub offline_edge: Option<bool>,
    pub edge_reply: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct SimTurnResponse {
    pub sim_id: String,
    pub phase: SimPhase,
    pub agent_reply: String,
    pub intent: String,
    pub disposition: Option<String>,
    pub latency_ms: f64,
    pub used_llm: bool,
    pub grounded: bool,
    pub turn_count: u32,
}

#[derive(Default)]
pub struct CallSimStore {
    sessions: HashMap<String, CallSimSession>,
}

impl CallSimStore {
    pub fn new() -> Self {
        Self {
            sessions: HashMap::new(),
        }
    }
}

pub type SharedSimStore = Arc<RwLock<CallSimStore>>;

pub fn new_shared_store() -> SharedSimStore {
    Arc::new(RwLock::new(CallSimStore::new()))
}

fn now_unix() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

fn intent_name(i: CallIntent) -> &'static str {
    match i {
        CallIntent::Confirm => "confirm",
        CallIntent::Cancel => "cancel",
        CallIntent::Reschedule => "reschedule",
        CallIntent::FaqWhen => "faq_when",
        CallIntent::FaqFee => "faq_fee",
        CallIntent::Callback => "callback",
        CallIntent::Escalate => "escalate",
        CallIntent::Ambiguous => "ambiguous",
    }
}

impl CallSimStore {
    pub fn start(&mut self, req: SimStartRequest) -> Result<CallSimSession, String> {
        let merchant = req
            .merchant_name
            .as_deref()
            .unwrap_or("BMS Merchant")
            .to_string();
        let phone = req
            .customer_phone
            .as_deref()
            .unwrap_or("+8801712345678")
            .to_string();
        let profile = req
            .profile_id
            .as_deref()
            .unwrap_or("cod_confirm")
            .to_string();
        let persona = req
            .persona_mode
            .as_deref()
            .unwrap_or("friendly")
            .to_string();
        let direction = req.direction.as_deref().unwrap_or("sim").to_string();
        let bypass = req.sim_bypass_window.unwrap_or(true); // local sim default

        if !bypass {
            use super::guard::TelephonyGuard;
            let dnc = &["+8801700000000", "+8801800000000", "01700000000"];
            TelephonyGuard::can_make_outbound_call(&phone, dnc)?;
        }

        let mut ctx = CallContext::from_prefetch(&merchant, &phone, &profile, req.prefetch.as_ref());
        if let Some(lang) = req.language {
            ctx.language = lang;
        }

        let id = format!("sim_{}_{}", now_unix(), phone.replace('+', ""));
        let open = opening_line(&ctx);
        let transcript = vec![TranscriptLine {
            role: "agent".into(),
            seat: "a".into(),
            text: open.clone(),
            intent: Some("opening".into()),
            latency_ms: 0.0,
            used_llm: false,
        }];

        let session = CallSimSession {
            id: id.clone(),
            phase: SimPhase::Active,
            direction,
            profile_id: profile,
            persona_mode: persona,
            context: ctx,
            transcript,
            disposition: None,
            sim_bypass_window: bypass,
            max_turns: 40,
            turn_count: 0,
            started_unix: now_unix(),
        };
        self.sessions.insert(id, session.clone());
        Ok(session)
    }

    pub fn get(&self, id: &str) -> Option<CallSimSession> {
        self.sessions.get(id).cloned()
    }

    pub fn utter(&mut self, id: &str, req: SimUtterRequest) -> Result<SimTurnResponse, String> {
        let start = Instant::now();
        let session = self
            .sessions
            .get_mut(id)
            .ok_or_else(|| format!("sim not found: {id}"))?;

        if session.phase == SimPhase::Ended {
            return Err("sim already ended".into());
        }
        session.phase = SimPhase::Active;
        session.turn_count += 1;
        if session.turn_count > session.max_turns {
            session.phase = SimPhase::Ended;
            session.disposition = Some("escalated".into());
            return Err("max turns exceeded".into());
        }

        let seat = req.seat.unwrap_or_else(|| "b".into());
        session.transcript.push(TranscriptLine {
            role: "customer".into(),
            seat: seat.clone(),
            text: req.text.clone(),
            intent: None,
            latency_ms: 0.0,
            used_llm: false,
        });

        let resolved = resolve_turn(&req.text, &session.context);
        let mut used_llm = resolved.used_llm;
        let mut reply = resolved.reply;
        let intent = resolved.intent;

        if intent == CallIntent::Ambiguous {
            used_llm = true;
            if req.offline_edge.unwrap_or(true) {
                reply = req.edge_reply.clone().unwrap_or_else(|| {
                    let ctx = &session.context;
                    if ctx.language == "en" {
                        format!(
                            "Sorry — about order {}, total {} {}. Confirm?",
                            ctx.order_id,
                            ctx.amount_str(),
                            ctx.currency
                        )
                    } else {
                        format!(
                            "Ektu clear korben? Order {}, total {} {}. Confirm korbo?",
                            ctx.order_id,
                            ctx.amount_str(),
                            ctx.currency
                        )
                    }
                });
            } else {
                // Placeholder for live Tier-1 LLM hook — still grounded template
                let _persona = CallPersonas::get_prompt(&session.persona_mode, &session.context.merchant_name);
                let _prompt = CallPersonas::call_system_prompt(
                    &session.context.merchant_name,
                    &session.persona_mode,
                    &session.context,
                    &session.profile_id,
                );
                reply = format!(
                    "Order {} — {} {}. Confirm kore dibo?",
                    session.context.order_id,
                    session.context.amount_str(),
                    session.context.currency
                );
            }
        }

        reply = ground_reply(&reply, &session.context);
        let latency = start.elapsed().as_secs_f64() * 1000.0;

        if let Some(d) = resolved.disposition_hint {
            session.disposition = Some(d.to_string());
            if matches!(
                intent,
                CallIntent::Confirm | CallIntent::Cancel | CallIntent::Reschedule | CallIntent::Escalate | CallIntent::Callback
            ) {
                // keep active for follow-ups unless hangup
            }
        }

        session.transcript.push(TranscriptLine {
            role: "agent".into(),
            seat: "a".into(),
            text: reply.clone(),
            intent: Some(intent_name(intent).into()),
            latency_ms: latency,
            used_llm,
        });

        Ok(SimTurnResponse {
            sim_id: session.id.clone(),
            phase: session.phase.clone(),
            agent_reply: reply,
            intent: intent_name(intent).into(),
            disposition: session.disposition.clone(),
            latency_ms: latency,
            used_llm,
            grounded: true,
            turn_count: session.turn_count,
        })
    }

    pub fn hangup(&mut self, id: &str, disposition: Option<String>) -> Result<CallRecord, String> {
        let session = self
            .sessions
            .get_mut(id)
            .ok_or_else(|| format!("sim not found: {id}"))?;
        session.phase = SimPhase::Ended;
        if let Some(d) = disposition {
            session.disposition = Some(d);
        }
        let disp = session
            .disposition
            .clone()
            .unwrap_or_else(|| "no_answer".into());
        let duration = (now_unix().saturating_sub(session.started_unix)) as u32;
        let transcript: Vec<Value> = session
            .transcript
            .iter()
            .map(|t| {
                json!({
                    "role": t.role,
                    "seat": t.seat,
                    "text": t.text,
                    "intent": t.intent,
                    "latency_ms": t.latency_ms,
                    "used_llm": t.used_llm,
                })
            })
            .collect();

        Ok(CallLogger::create_record_with_direction(
            &session.id,
            &session.context.customer_phone,
            duration,
            &disp,
            transcript,
            &session.direction,
        ))
    }
}
