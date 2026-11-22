use hmac::{Hmac, Mac};
use sha2::Sha256;

type HmacSha256 = Hmac<Sha256>;

pub struct FacebookSignature;

impl FacebookSignature {
    pub fn compute_signature(payload: &[u8], app_secret: &str) -> String {
        let mut mac = HmacSha256::new_from_slice(app_secret.as_bytes())
            .expect("HMAC can take key of any size");
        mac.update(payload);
        let result = mac.finalize();
        hex::encode(result.into_bytes())
    }

    pub fn verify(payload: &[u8], signature_header: &str, app_secret: &str) -> bool {
        let expected_prefix = "sha256=";
        if !signature_header.starts_with(expected_prefix) {
            return false;
        }

        let hex_signature = &signature_header[expected_prefix.len()..];
        let Ok(signature_bytes) = hex::decode(hex_signature) else {
            return false;
        };

        let Ok(mut mac) = HmacSha256::new_from_slice(app_secret.as_bytes()) else {
            return false;
        };

        mac.update(payload);
        mac.verify_slice(&signature_bytes).is_ok()
    }
}
