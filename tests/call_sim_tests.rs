use agent::call::{
    classify_intent, ground_reply, is_fact_grounded, resolve_turn, CallContext, CallIntent,
    CallSimStore, SimStartRequest, SimUtterRequest, TelephonyGuard,
};
use serde_json::json;

#[test]
fn intent_confirm_cancel_reschedule_faq() {
    assert_eq!(classify_intent("Haa, pathiye den"), CallIntent::Confirm);
    assert_eq!(classify_intent("yes confirm"), CallIntent::Confirm);
    assert_eq!(classify_intent("Na, cancel kore den"), CallIntent::Cancel);
    assert_eq!(classify_intent("reschedule for tomorrow"), CallIntent::Reschedule);
    assert_eq!(classify_intent("Delivery kobe pabo?"), CallIntent::FaqWhen);
    assert_eq!(classify_intent("Delivery charge koto?"), CallIntent::FaqFee);
    assert_eq!(classify_intent("xyz ???"), CallIntent::Ambiguous);
}

#[test]
fn happy_path_confirm_under_50ms_no_llm() {
    let ctx = CallContext::demo_cod("TrendyMart", "+8801712345678");
    let start = std::time::Instant::now();
    let r = resolve_turn("Haa, pathiye den", &ctx);
    let ms = start.elapsed().as_secs_f64() * 1000.0;
    assert!(!r.used_llm);
    assert_eq!(r.intent, CallIntent::Confirm);
    assert_eq!(r.disposition_hint, Some("confirmed"));
    assert!(r.reply.contains("ORD-1001"));
    assert!(r.reply.contains("2450") || r.reply.contains(&ctx.amount_str()));
    assert!(is_fact_grounded(&r.reply, &ctx));
    assert!(ms < 50.0, "happy-path latency {ms}ms exceeds 50ms");
}

#[test]
fn grounding_strips_ai_and_unknown_money() {
    let ctx = CallContext::demo_cod("TrendyMart", "+8801712345678");
    let bad = "I am an AI. Please pay 99999 Taka now.";
    let g = ground_reply(bad, &ctx);
    assert!(!g.to_lowercase().contains("i am an ai"));
    assert!(g.contains("ORD-1001") || g.contains("2450"));
}

#[test]
fn sim_cod_confirm_flow_accuracy() {
    let mut store = CallSimStore::new();
    let session = store
        .start(SimStartRequest {
            merchant_name: Some("TrendyMart".into()),
            customer_phone: Some("+8801911111111".into()),
            profile_id: Some("cod_confirm".into()),
            persona_mode: Some("friendly".into()),
            direction: Some("sim".into()),
            prefetch: Some(json!({
                "order_id": "ORD-1001",
                "customer_name": "Shoaib",
                "amount": 2450.0,
                "currency": "Taka",
                "address": "Mirpur, Dhaka",
                "delivery_fee": 70.0,
                "language": "bn"
            })),
            sim_bypass_window: Some(true),
            language: Some("bn".into()),
        })
        .expect("start");

    let fee = store
        .utter(
            &session.id,
            SimUtterRequest {
                seat: Some("b".into()),
                text: "Delivery charge koto?".into(),
                offline_edge: Some(true),
                edge_reply: None,
            },
        )
        .unwrap();
    assert_eq!(fee.intent, "faq_fee");
    assert!(!fee.used_llm);
    assert!(fee.agent_reply.contains("70"));
    assert!(fee.latency_ms < 50.0);

    let conf = store
        .utter(
            &session.id,
            SimUtterRequest {
                seat: Some("b".into()),
                text: "Haa, pathiye den".into(),
                offline_edge: Some(true),
                edge_reply: None,
            },
        )
        .unwrap();
    assert_eq!(conf.intent, "confirm");
    assert_eq!(conf.disposition.as_deref(), Some("confirmed"));
    assert!(!conf.used_llm);
    assert!(conf.latency_ms < 50.0);

    let rec = store.hangup(&session.id, None).unwrap();
    assert_eq!(rec.disposition, "confirmed");
    assert_eq!(rec.direction, "sim");
    assert!(rec.transcript.len() >= 3);
}

#[test]
fn sim_cancel_and_inbound_support_opening() {
    let mut store = CallSimStore::new();
    let session = store
        .start(SimStartRequest {
            merchant_name: Some("BD Gadgets".into()),
            customer_phone: Some("+8801922222222".into()),
            profile_id: Some("inbound_support".into()),
            persona_mode: Some("friendly".into()),
            direction: Some("inbound".into()),
            prefetch: None,
            sim_bypass_window: Some(true),
            language: Some("bn".into()),
        })
        .unwrap();
    assert!(session
        .transcript
        .first()
        .unwrap()
        .text
        .to_lowercase()
        .contains("bd gadgets")
        || session.transcript.first().unwrap().text.contains("Assalamu"));

    let cancel = store
        .utter(
            &session.id,
            SimUtterRequest {
                seat: Some("b".into()),
                text: "Order cancel kore den".into(),
                offline_edge: Some(true),
                edge_reply: None,
            },
        )
        .unwrap();
    assert_eq!(cancel.intent, "cancel");
    assert_eq!(cancel.disposition.as_deref(), Some("cancelled"));
}

#[test]
fn disposition_fixture_accuracy_batch() {
    let ctx = CallContext::demo_cod("Shop", "+8801710000000");
    let cases = [
        ("yes", "confirmed"),
        ("cancel please", "cancelled"),
        ("reschedule later", "rescheduled"),
        ("call me back", "callback"),
        ("I want a human manager", "escalated"),
    ];
    let mut ok = 0;
    for (utt, want) in cases {
        let r = resolve_turn(utt, &ctx);
        if r.disposition_hint == Some(want) {
            ok += 1;
        }
    }
    let acc = ok as f64 / cases.len() as f64;
    assert!(acc >= 0.95, "disposition accuracy {acc} < 0.95 ({ok}/{})", cases.len());
}

#[test]
fn sim_bypass_allows_outside_window_but_dnc_still_blocks() {
    assert!(TelephonyGuard::can_make_outbound_call_opts(
        "+8801912345678",
        &["+8801700000000"],
        true
    )
    .is_ok());
    assert!(TelephonyGuard::can_make_outbound_call_opts(
        "+8801700000000",
        &["+8801700000000"],
        true
    )
    .is_err());
}

#[test]
fn latency_p50_p95_happy_path() {
    let ctx = CallContext::demo_cod("M", "+8801711111111");
    let mut samples = Vec::new();
    for _ in 0..40 {
        let t0 = std::time::Instant::now();
        let _ = resolve_turn("Haa thik ache", &ctx);
        samples.push(t0.elapsed().as_secs_f64() * 1000.0);
    }
    samples.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let p50 = samples[samples.len() / 2];
    let p95 = samples[(samples.len() as f64 * 0.95) as usize];
    assert!(p50 < 50.0, "p50={p50}");
    assert!(p95 < 50.0, "p95={p95}");
}

#[test]
fn call_profiles_yaml_load() {
    let p = agent::call::CallPersonas::load_profile("cod_confirm");
    assert!(p.is_some());
    assert_eq!(p.unwrap().id.as_deref(), Some("cod_confirm"));
}
