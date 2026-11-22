use serde::{Deserialize, Serialize};
use std::collections::{HashMap, VecDeque};
use std::sync::Arc;
use tokio::sync::RwLock;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ContentAnchor {
    pub tenant_id: String,
    pub ref_id: String,
    pub customer_id: Option<String>,
    pub product_id: Option<String>,
    pub title: String,
    pub variant: serde_json::Value,
    pub quoted_price: Option<f64>,
    pub customization_state: serde_json::Value,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct EpisodeSummary {
    pub episode_id: String,
    pub tenant_id: String,
    pub customer_id: String,
    pub channel: String,
    pub topic: String,
    pub products: Vec<String>,
    pub outcome: String,
    pub summary_text: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct HotTurn {
    pub role: String,
    pub content: String,
}

#[derive(Clone, Default)]
pub struct SessionMemoryStore {
    hot_turns: Arc<RwLock<HashMap<String, VecDeque<HotTurn>>>>,
    anchors: Arc<RwLock<HashMap<String, ContentAnchor>>>,
    episodes: Arc<RwLock<HashMap<String, Vec<EpisodeSummary>>>>,
}

impl SessionMemoryStore {
    pub fn new() -> Self {
        Self::default()
    }

    fn hot_key(tenant_id: &str, channel: &str, customer_id: &str) -> String {
        format!("{tenant_id}:{channel}:{customer_id}")
    }

    fn anchor_key(tenant_id: &str, ref_id: &str) -> String {
        format!("{tenant_id}:{ref_id}")
    }

    fn cust_key(tenant_id: &str, customer_id: &str) -> String {
        format!("{tenant_id}:{customer_id}")
    }

    pub async fn append_turn(&self, tenant_id: &str, channel: &str, customer_id: &str, role: &str, content: &str) {
        let key = Self::hot_key(tenant_id, channel, customer_id);
        let mut map = self.hot_turns.write().await;
        let ring = map.entry(key).or_insert_with(|| VecDeque::with_capacity(8));
        if ring.len() >= 8 {
            ring.pop_front();
        }
        ring.push_back(HotTurn {
            role: role.to_string(),
            content: content.to_string(),
        });
    }

    pub async fn get_hot_turns(&self, tenant_id: &str, channel: &str, customer_id: &str) -> Vec<HotTurn> {
        let key = Self::hot_key(tenant_id, channel, customer_id);
        self.hot_turns
            .read()
            .await
            .get(&key)
            .map(|r| r.iter().cloned().collect())
            .unwrap_or_default()
    }

    pub async fn put_anchor(&self, anchor: ContentAnchor) {
        let key = Self::anchor_key(&anchor.tenant_id, &anchor.ref_id);
        self.anchors.write().await.insert(key, anchor);
    }

    pub async fn get_anchor(&self, tenant_id: &str, ref_id: &str) -> Option<ContentAnchor> {
        let key = Self::anchor_key(tenant_id, ref_id);
        self.anchors.read().await.get(&key).cloned()
    }

    pub async fn save_episode(&self, ep: EpisodeSummary) {
        let key = Self::cust_key(&ep.tenant_id, &ep.customer_id);
        let mut map = self.episodes.write().await;
        let list = map.entry(key).or_default();
        list.insert(0, ep);
        if list.len() > 30 {
            list.truncate(30);
        }
    }

    pub async fn search_episodes(&self, tenant_id: &str, customer_id: &str, query: &str, limit: usize) -> Vec<EpisodeSummary> {
        let key = Self::cust_key(tenant_id, customer_id);
        let map = self.episodes.read().await;
        let Some(list) = map.get(&key) else {
            return Vec::new();
        };
        if query.trim().is_empty() {
            return list.iter().take(limit).cloned().collect();
        }
        let q_lower = query.to_lowercase();
        let q_words: Vec<&str> = q_lower.split_whitespace().collect();
        let mut scored: Vec<(usize, usize, EpisodeSummary)> = list
            .iter()
            .enumerate()
            .map(|(idx, ep)| {
                let hay = format!("{} {} {}", ep.topic, ep.products.join(" "), ep.summary_text).to_lowercase();
                let score = q_words.iter().filter(|w| hay.contains(*w)).count();
                (score, idx, ep.clone())
            })
            .collect();
        scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        scored.into_iter().take(limit).map(|x| x.2).collect()
    }
}
