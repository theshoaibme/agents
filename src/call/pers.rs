use super::context::CallContext;
use serde::Deserialize;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Clone, Debug, Deserialize, Default)]
pub struct CallProfileYaml {
    pub id: Option<String>,
    pub name: Option<String>,
    pub direction: Option<String>,
    pub accent: Option<String>,
    pub tone: Option<String>,
    pub persona_mode: Option<String>,
    pub goal: Option<String>,
    pub allowed_intents: Option<Vec<String>>,
    pub forbidden_topics: Option<Vec<String>>,
}

pub struct CallPersonas;

impl CallPersonas {
    pub fn profiles_dir() -> PathBuf {
        // agent/config/call_profiles relative to CARGO_MANIFEST_DIR
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("config/call_profiles")
    }

    pub fn load_profile(profile_id: &str) -> Option<CallProfileYaml> {
        let path = Self::profiles_dir().join(format!("{profile_id}.yaml"));
        Self::load_profile_path(&path)
    }

    pub fn load_profile_path(path: &Path) -> Option<CallProfileYaml> {
        let raw = fs::read_to_string(path).ok()?;
        serde_yaml::from_str(&raw).ok()
    }

    pub fn get_prompt(mode: &str, merchant_name: &str) -> String {
        match mode {
            "professional" => format!(
                "You are a human telephony rep for {merchant_name}.\n\
                Tone: Professional / Formal. Pronouns: আপনি / আপনার. Calm, short, respectful.\n\
                Never say you are an AI. Never invent prices or addresses."
            ),
            "casual" => format!(
                "You are a friendly brand rep for {merchant_name}.\n\
                Tone: Casual Banglish/BN youth. Short, natural.\n\
                Never say you are an AI. Never invent prices or addresses."
            ),
            "vip" => format!(
                "You are an Executive Concierge Representative for {merchant_name}.\n\
                Persona & Tone: VIP / Concierge Mode.\n\
                Style: Ultra-polite, Sir/Ma'am, discreet, short.\n\
                Never say you are an AI. Never invent prices or addresses."
            ),
            _ => format!(
                "You are an Organic Human Sales Rep for {merchant_name}.\n\
                Persona & Tone: Friendly / E-Commerce Mode.\n\
                Voice Style: Warm, polite, short phone speech.\n\
                Strict Anti-Robot Rule: Never say 'I am an automated assistant... press 1'.\n\
                Never invent prices, addresses, or order IDs."
            ),
        }
    }

    pub fn call_system_prompt(
        merchant_name: &str,
        persona_mode: &str,
        ctx: &CallContext,
        profile_id: &str,
    ) -> String {
        let overlay = Self::get_prompt(persona_mode, merchant_name);
        let goal = Self::load_profile(profile_id)
            .and_then(|p| p.goal)
            .unwrap_or_else(|| "Complete the call goal briefly.".into());
        format!(
            "# Calling agent (phone)\n\n\
             You are on a live phone call for {merchant_name}. Null AI identity — speak as a real human.\n\n\
             ## Hard rules\n\
             - Max 2 short sentences. Match bn/en/Banglish.\n\
             - Never say you are an AI. Never invent facts.\n\
             - No OTP/PIN requests.\n\n\
             ## CallContext\n\
             {}\n\n\
             ## Character\n\
             {overlay}\n\n\
             ## Goal\n\
             {goal}\n",
            ctx.to_prompt_block()
        )
    }
}
