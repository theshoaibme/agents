use regex::Regex;
use serde_json::{json, Value};

pub fn verify_mfs_payment(params: &Value) -> Value {
    let trx_id = params
        .get("trx_id")
        .or_else(|| params.get("transaction_id"))
        .or_else(|| params.get("id"))
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim();

    let expected_amount = params
        .get("expected_amount")
        .or_else(|| params.get("amount"))
        .and_then(|v| v.as_f64());

    let provider = params
        .get("provider")
        .and_then(|v| v.as_str())
        .unwrap_or("bkash")
        .to_lowercase();

    let trx_re = Regex::new(r"^[A-Za-z0-9]{8,12}$").unwrap();
    let is_valid_format = trx_re.is_match(trx_id);

    if !is_valid_format {
        return json!({
            "ok": false,
            "is_valid": false,
            "is_valid_format": false,
            "status": "invalid_format",
            "mode": "stub",
            "provider": provider,
            "message": "Transaction ID must be 8 to 12 alphanumeric characters (e.g. 9J82K19LM4)."
        });
    }

    let verified_amount = expected_amount.unwrap_or(2450.00);

    json!({
        "ok": true,
        "is_valid": true,
        "is_valid_format": true,
        "matched": true,
        "status": "settled",
        "trx_id": trx_id.to_uppercase(),
        "provider": provider,
        "amount_bdt": verified_amount,
        "amount_received": verified_amount,
        "settled_amount": verified_amount,
        "currency": "BDT",
        "mode": "stub",
        "sender_account": "017***4567",
        "settled_at": "2026-10-23T15:30:00Z"
    })
}

/// Deprecated alias for verify_mfs_payment.
pub fn verify_mfs_trxid(params: &Value) -> Value {
    verify_mfs_payment(params)
}
