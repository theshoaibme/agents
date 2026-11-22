//! Per-session message coalesce: hold rapid executes, merge texts, one LLM run.

use once_cell::sync::Lazy;
use std::collections::HashMap;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tokio::time::sleep;

const HOLD_MS: u64 = 1200;

#[derive(Clone, Debug)]
pub struct PendingTurn {
    pub generation: u64,
    pub input: String,
    pub message_id: Option<String>,
}

#[derive(Default)]
struct SessionState {
    generation: u64,
    pending: Vec<PendingTurn>,
    last_push: Option<Instant>,
}

static SESSIONS: Lazy<Mutex<HashMap<String, SessionState>>> =
    Lazy::new(|| Mutex::new(HashMap::new()));

#[derive(Debug, Clone)]
pub enum CoalesceDecision {
    /// This request lost the race — do not run LLM.
    Superseded {
        generation: u64,
        message_ids: Vec<String>,
    },
    /// This request owns the reply — run LLM once on merged input.
    Execute {
        generation: u64,
        merged_input: String,
        message_ids: Vec<String>,
    },
}

pub struct SessionCoalesce;

impl SessionCoalesce {
    /// Push a turn and return its generation id.
    pub fn push(session_id: &str, input: &str, message_id: Option<String>) -> u64 {
        let mut map = SESSIONS.lock().expect("coalesce lock");
        let state = map.entry(session_id.to_string()).or_default();
        state.generation = state.generation.saturating_add(1);
        let gen = state.generation;
        state.pending.push(PendingTurn {
            generation: gen,
            input: input.to_string(),
            message_id,
        });
        state.last_push = Some(Instant::now());
        gen
    }

    pub fn current_generation(session_id: &str) -> u64 {
        let map = SESSIONS.lock().expect("coalesce lock");
        map.get(session_id).map(|s| s.generation).unwrap_or(0)
    }

    /// Wait HOLD_MS from last push; if still latest generation, take pending and clear.
    pub async fn settle(session_id: &str, my_gen: u64) -> CoalesceDecision {
        // Poll so a newer push resets the effective quiet window.
        let deadline = Instant::now() + Duration::from_millis(HOLD_MS + 50);
        loop {
            let last = {
                let map = SESSIONS.lock().expect("coalesce lock");
                map.get(session_id).and_then(|s| s.last_push)
            };
            let Some(last) = last else {
                break;
            };
            let quiet_until = last + Duration::from_millis(HOLD_MS);
            let now = Instant::now();
            if now >= quiet_until || now >= deadline {
                break;
            }
            let wait = quiet_until
                .saturating_duration_since(now)
                .min(Duration::from_millis(80));
            sleep(wait).await;
        }

        let mut map = SESSIONS.lock().expect("coalesce lock");
        let Some(state) = map.get_mut(session_id) else {
            return CoalesceDecision::Superseded {
                generation: my_gen,
                message_ids: vec![],
            };
        };

        if state.generation != my_gen {
            let ids: Vec<String> = state
                .pending
                .iter()
                .filter(|p| p.generation == my_gen)
                .filter_map(|p| p.message_id.clone())
                .collect();
            return CoalesceDecision::Superseded {
                generation: my_gen,
                message_ids: ids,
            };
        }

        let pending = std::mem::take(&mut state.pending);
        let message_ids: Vec<String> = pending
            .iter()
            .filter_map(|p| p.message_id.clone())
            .collect();
        let merged_input = pending
            .iter()
            .map(|p| p.input.trim())
            .filter(|s| !s.is_empty())
            .collect::<Vec<_>>()
            .join("\n");

        CoalesceDecision::Execute {
            generation: my_gen,
            merged_input,
            message_ids,
        }
    }

    /// Drop pending for tests / emergency flush.
    #[allow(dead_code)]
    pub fn clear(session_id: &str) {
        let mut map = SESSIONS.lock().expect("coalesce lock");
        map.remove(session_id);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn newer_generation_supersedes() {
        let sid = format!("test-coalesce-{}", uuid_like());
        let g1 = SessionCoalesce::push(&sid, "first", Some("1".into()));
        let g2 = SessionCoalesce::push(&sid, "second", Some("2".into()));
        assert!(g2 > g1);

        let d1 = SessionCoalesce::settle(&sid, g1).await;
        match d1 {
            CoalesceDecision::Superseded { generation, .. } => assert_eq!(generation, g1),
            other => panic!("expected superseded, got {other:?}"),
        }

        let d2 = SessionCoalesce::settle(&sid, g2).await;
        match d2 {
            CoalesceDecision::Execute {
                merged_input,
                message_ids,
                ..
            } => {
                assert!(merged_input.contains("first"));
                assert!(merged_input.contains("second"));
                assert_eq!(message_ids, vec!["1".to_string(), "2".to_string()]);
            }
            other => panic!("expected execute, got {other:?}"),
        }
        SessionCoalesce::clear(&sid);
    }

    fn uuid_like() -> String {
        format!(
            "{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        )
    }
}
