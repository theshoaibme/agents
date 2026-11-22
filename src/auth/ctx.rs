use axum::{
    async_trait,
    extract::FromRequestParts,
    http::{request::Parts, StatusCode},
    Json,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TenantContext {
    pub tenant_id: String,
    pub user_id: Option<String>,
    pub role: String,
    pub permissions: Vec<String>,
}

impl TenantContext {
    pub fn new(tenant_id: &str, role: &str) -> Self {
        Self {
            tenant_id: tenant_id.to_string(),
            user_id: None,
            role: role.to_string(),
            permissions: vec!["agent.execute".into(), "chat.completion".into()],
        }
    }

    pub fn has_permission(&self, permission: &str) -> bool {
        self.role == "super_admin"
            || self.role == "merchant_admin"
            || self.permissions.iter().any(|p| p == permission)
    }

    pub fn validate_tenant_access(&self, requested_tenant_id: &str) -> bool {
        self.role == "super_admin" || self.tenant_id == requested_tenant_id
    }
}

#[async_trait]
impl<S> FromRequestParts<S> for TenantContext
where
    S: Send + Sync,
{
    type Rejection = (StatusCode, Json<Value>);

    async fn from_request_parts(parts: &mut Parts, _state: &S) -> Result<Self, Self::Rejection> {
        let tenant_id = parts
            .headers
            .get("X-Tenant-ID")
            .and_then(|v| v.to_str().ok())
            .unwrap_or("default_tenant")
            .to_string();

        let role = parts
            .headers
            .get("X-Tenant-Role")
            .and_then(|v| v.to_str().ok())
            .unwrap_or("merchant_admin")
            .to_string();

        let user_id = parts
            .headers
            .get("X-User-ID")
            .and_then(|v| v.to_str().ok())
            .map(|s| s.to_string());

        let permissions = vec![
            "agent.execute".to_string(),
            "chat.completion".to_string(),
            "catalog.read".to_string(),
            "orders.manage".to_string(),
        ];

        Ok(TenantContext {
            tenant_id,
            user_id,
            role,
            permissions,
        })
    }
}
