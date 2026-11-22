import time
from fastapi.testclient import TestClient

from main import app
from memory.tiers import ContentAnchor, CustomerMemoryProfile, EpisodeSummary, ThreeTierMemoryStore
from providers.router import ModelRouter, ProviderAdapter
from voice.session_manager import CallSessionManager


def test_multi_model_router_resolves_any_provider():
    router = ModelRouter()
    catalog = router.list_models()
    providers = {m["provider"] for m in catalog}
    assert {"agentrouter", "groq", "gemini", "openai_compatible", "ollama"}.issubset(providers)

    spec_gem = router.resolve("gemini/gemini-2.5-flash")
    assert spec_gem.provider == "gemini"
    assert spec_gem.protocol == "gemini"
    assert spec_gem.model_id == "gemini-2.5-flash"

    payload_gem = ProviderAdapter.build_payload(spec_gem, [{"role": "user", "content": "hi"}], system="sys")
    assert payload_gem["contents"][0]["parts"][0]["text"] == "hi"
    assert payload_gem["systemInstruction"]["parts"][0]["text"] == "sys"

    spec_oai = router.resolve("openai_gpt4o_mini")
    assert spec_oai.protocol == "openai"
    payload_oai = ProviderAdapter.build_payload(spec_oai, [{"role": "user", "content": "dam koto"}], system="sales")
    assert payload_oai["messages"][0]["role"] == "system"


def test_three_tier_memory_returning_customer_and_ref_anchor(tmp_path):
    store = ThreeTierMemoryStore(db_path=tmp_path / "mem.sqlite", hot_max_turns=4)
    tenant = "shop_dhaka_01"
    cust = "fb_user_991"

    store.upsert_profile(
        CustomerMemoryProfile(
            tenant_id=tenant,
            customer_id=cust,
            name="Rahim",
            area="Dhanmondi",
            lang="mix",
            preferences={"size": "M", "color": "Black"},
            lost_sale_reasons=["high_delivery_charge"],
        )
    )

    # Simulate 30-day-old conversation episodes
    old_ts = time.time() - (30 * 86400)
    store.save_episode(
        EpisodeSummary(
            episode_id="ep_1",
            tenant_id=tenant,
            customer_id=cust,
            channel="messenger",
            topic="Black Polo T-Shirt",
            products=["polo_black_m"],
            outcome="abandoned_delivery_charge",
            summary_text="Customer asked about Black Polo size M (850 BDT), paused due to 130 BDT delivery charge.",
            created_at=old_ts,
        )
    )
    store.save_episode(
        EpisodeSummary(
            episode_id="ep_2",
            tenant_id=tenant,
            customer_id=cust,
            channel="messenger",
            topic="Denim Jeans",
            products=["jeans_32"],
            outcome="completed",
            summary_text="Ordered 1x Denim Jeans size 32.",
            created_at=old_ts - 1000,
        )
    )

    # 1. Returning customer mentions topic without ref_id -> gets compact top-3 episodes, not raw chat
    ctx_topic = store.build_lean_context(tenant, cust, query="black polo free delivery ache?")
    assert ctx_topic["memory_mode"] == "hot_plus_episodes"
    assert ctx_topic["customer_profile"]["name"] == "Rahim"
    assert ctx_topic["recalled_episodes"][0]["topic"] == "Black Polo T-Shirt"

    # 2. Returning customer clicks previous content card (ref_id) -> O(1) anchor resolution, zero episode scan
    store.put_anchor(
        ContentAnchor(
            tenant_id=tenant,
            ref_id="msg_card_778",
            customer_id=cust,
            product_id="polo_black_m",
            title="Black Polo T-Shirt",
            variant={"size": "M", "color": "Black"},
            quoted_price=850.0,
            customization_state={"gift_wrap": False},
        )
    )
    ctx_click = store.build_lean_context(tenant, cust, query="change size to L", ref_id="msg_card_778")
    assert ctx_click["memory_mode"] == "anchor_o1"
    assert ctx_click["anchor"]["product_id"] == "polo_black_m"
    assert ctx_click["anchor"]["quoted_price"] == 850.0
    assert ctx_click["recalled_episodes"] == []


def test_call_session_manager_lifecycle(tmp_path):
    mgr = CallSessionManager(db_path=tmp_path / "calls.sqlite")
    s = mgr.start_session(
        tenant_id="shop_dhaka_01",
        customer_phone="01711000000",
        profile_id="cod_confirm",
        order_id="ORD-101",
        prefetch={"amount": 920},
    )
    assert s.phase == "active"
    mgr.append_turn(s.session_id, "customer", "Hae order ta confirm", barge_in=True)
    loaded = mgr.get_session(s.session_id)
    assert loaded is not None
    assert loaded.barge_in_active is True
    assert len(loaded.transcript) == 1

    ended = mgr.end_session(s.session_id, disposition="confirmed")
    assert ended is not None
    assert ended.phase == "ended"
    assert ended.disposition == "confirmed"


def test_api_routes_models_memory_and_call_session():
    client = TestClient(app)

    r_models = client.get("/api/ai/v1/models")
    assert r_models.status_code == 200
    assert len(r_models.json()["models"]) >= 5

    r_anchor = client.post(
        "/api/ai/v1/memory/anchor",
        json={
            "tenant_id": "t1",
            "ref_id": "card_42",
            "customer_id": "c1",
            "product_id": "sku_1",
            "title": "Blue Panjabi",
            "variant": {"size": "L"},
            "quoted_price": 1450.0,
        },
    )
    assert r_anchor.status_code == 200

    r_mem = client.get("/api/ai/v1/memory/c1", params={"tenant_id": "t1", "ref_id": "card_42"})
    assert r_mem.status_code == 200
    assert r_mem.json()["memory_mode"] == "anchor_o1"
    assert r_mem.json()["anchor"]["title"] == "Blue Panjabi"

    r_call = client.post(
        "/api/telephony/v1/calls/session",
        json={"tenant_id": "t1", "customer_phone": "01711000000", "order_id": "ORD-9"},
    )
    assert r_call.status_code == 200
    sid = r_call.json()["session"]["session_id"]

    r_end = client.post(f"/api/telephony/v1/calls/session/{sid}/end", json={"disposition": "confirmed"})
    assert r_end.status_code == 200
    assert r_end.json()["session"]["phase"] == "ended"
