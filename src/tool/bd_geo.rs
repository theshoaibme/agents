use once_cell::sync::Lazy;
use regex::Regex;
use serde::Deserialize;
use std::sync::Mutex;

#[derive(Debug, Clone, Deserialize)]
pub struct BdFees {
    pub inside_dhaka_bdt: f64,
    pub outside_dhaka_bdt: f64,
}

#[derive(Debug, Clone, Deserialize)]
pub struct BdDistrict {
    pub name: String,
    pub bn: Option<String>,
    pub inside_dhaka: bool,
    pub delivery_fee_bdt: Option<f64>,
    pub aliases: Vec<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct BdDistrictsFile {
    pub phone_regex: Option<String>,
    pub fees: BdFees,
    pub districts: Vec<BdDistrict>,
}

static CATALOG: Lazy<Mutex<Option<BdDistrictsFile>>> = Lazy::new(|| Mutex::new(None));

fn load_catalog() -> BdDistrictsFile {
    let mut guard = CATALOG.lock().unwrap();
    if let Some(ref c) = *guard {
        return c.clone();
    }
    let raw = include_str!("../../config/bd_districts.yaml");
    let parsed: BdDistrictsFile =
        serde_yaml::from_str(raw).expect("bd_districts.yaml must parse");
    *guard = Some(parsed.clone());
    parsed
}

pub fn match_district(text: &str) -> Option<BdDistrict> {
    let catalog = load_catalog();
    let low = text.to_lowercase();
    let mut best: Option<BdDistrict> = None;
    let mut best_len = 0usize;
    for d in &catalog.districts {
        let mut candidates = d.aliases.clone();
        if let Some(bn) = &d.bn {
            candidates.push(bn.clone());
        }
        candidates.push(d.name.clone());
        for c in candidates {
            if c.is_empty() {
                continue;
            }
            let has_bn = c.chars().any(|ch| ('\u{0980}'..='\u{09FF}').contains(&ch));
            let hit = if has_bn {
                text.contains(&c)
            } else {
                low.contains(&c.to_lowercase())
            };
            if hit && c.chars().count() >= best_len {
                best_len = c.chars().count();
                best = Some(d.clone());
            }
        }
    }
    best
}

pub fn phone_from_text(text: &str) -> Option<String> {
    let catalog = load_catalog();
    let pattern = catalog
        .phone_regex
        .unwrap_or_else(|| r"(?:\+?88)?01[3-9]\d{8}".to_string());
    let re = Regex::new(&pattern).ok()?;
    re.find(text).map(|m| m.as_str().to_string())
}

pub fn fee_for(district: &Option<BdDistrict>) -> f64 {
    let catalog = load_catalog();
    if let Some(d) = district {
        if let Some(fee) = d.delivery_fee_bdt {
            return fee;
        }
        if d.inside_dhaka {
            return catalog.fees.inside_dhaka_bdt;
        }
    }
    catalog.fees.outside_dhaka_bdt
}
