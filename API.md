# BMS Autonomous Agent Workforce & AI Gateway — API Reference

## 1. Overview & Architecture

BMS AI Platform features a **hybrid multi-agent system** designed for high throughput, sub-millisecond guardrail enforcement, dynamic multi-tenant customization, and zero hardcoded business logic:

```mermaid
graph TD
    Client[Web / Mobile / POS / Webhook Clients] -->|HTTP / JSON with X-Tenant-ID| Gateway[BMS AI Server :8001]
    
    subgraph Rust Engine [High-Performance Core (Rust / Axum / Tokio)]
        Auth[Tenant Auth & RBAC Extractor] --> Guardrails[Deterministic Guardrails < 2ms]
        Guardrails --> PromptMgr[Dynamic Prompt Manager & Cache]
        PromptMgr --> Router[Supervisor Router Agent]
        
        Router --> Triage[Triage Agent - Tier 1 Fast]
        Router --> Sales[Sales SDR Agent - Tier 2 Standard]
        Router --> Order[Order & Address Agent - Tier 2 Standard]
        Router --> Logistics[Logistics Agent - Tier 1 Fast]
        Router --> Payment[Payment MFS Agent - Tier 2 Standard]
        Router --> Inventory[Inventory Analyst - Tier 3 Reasoning]
        Router --> Executive[Executive Briefing - Tier 3 Reasoning]
        Router --> Guardian[Safety Guardian - Tier 1 Fast]
        
        Sandbox[Sandboxed Business Tools] --- Triage
        Sandbox --- Order
        Sandbox --- Logistics
        Sandbox --- Payment
        Sandbox --- Inventory
    end
    
    subgraph Python Analytics Bridge [Data Science & Multimodal (Python)]
        PyOrch[Python Orchestrator] --> PyTools[Complex Data Tools & Computer Vision]
        PyOrch --> SharedPrompts[Shared agent/prompts/{role,route,tool,sys,ctx} + map.json]
    end
    
    Gateway --> RustEngine
    Gateway -.-> PythonBridge
    
    Triage -->|AgentRouter Gateway| LLM[(AgentRouter LLM Pool)]
    Sales --> LLM
    Inventory --> LLM
```

### Key Architectural Strengths:
- **Rust Runtime (`axum`, `tokio`):** Runs the primary production server on port `8001` with connection pooling, multi-tenant isolation, thread-safe template caching (`Arc<RwLock>`), and zero garbage collection pauses.
- **Python Runtime (`FastAPI`, `httpx`):** Runs side-by-side or as an analytics worker sharing the same prompt tree via `prompts/map.json` (folders: `role/`, `route/`, `tool/`, `sys/`, `ctx/`).
- **Zero Hardcoding:** All system prompts, tools protocols, and fallback responses live under `agent/prompts/` with short folder/file names. Logical keys (e.g. `sales`) resolve through `map.json`; business parameters are hydrated per-request or per-tenant.

---

## 2. Model Tiering Mapping

All requests are powered by AgentRouter's verified active models:

| Tier | Model ID | Latency Profile | Primary Workloads |
| :--- | :--- | :--- | :--- |
| **Tier 1 (Fast)** | `gpt-5.6-sol` | ~1.5s - 4.5s | Receptionist Triage, Courier Tracking, Guardrail Supervision |
| **Tier 2 (Standard)** | `gpt-6-astra` | ~4.0s - 12.0s | Consultative Sales, Address Normalization, MFS Payment Verification |
| **Tier 3 (Reasoning)** | `gpt-6.1-sol` | Deep Chain-of-Thought | Supply Chain Reordering, Dead Stock Detection, Executive Briefings |

---

## 3. Authentication & Multi-Tenancy

Every request must include tenant identification headers:

| Header Name | Type | Example | Description |
| :--- | :--- | :--- | :--- |
| `Content-Type` | `string` | `application/json` | Must be JSON. |
| `X-Tenant-ID` | `string` | `tenant_apex_01` | Unique tenant / organization identifier. |
| `X-Tenant-Role` | `string` | `merchant_admin` | Role: `super_admin`, `merchant_admin`, `agent_operator`, or `customer`. |

---

## 4. Endpoints Reference

### 4.1 Server Health & Status
#### `GET /health`
Returns system status, active models in all 3 tiers, and registered agents.

**Example Request:**
```bash
curl -s http://127.0.0.1:8001/health
```

**Example Response (200 OK):**
```json
{
  "active_models": {
    "tier_1_fast": "gpt-5.6-sol",
    "tier_2_standard": "gpt-6-astra",
    "tier_3_reasoning": "gpt-6.1-sol"
  },
  "gateway": "agentrouter.org",
  "registered_agents": [
    "triage", "sales", "order_address", "logistics",
    "payment", "inventory", "executive", "guardian"
  ],
  "runtime": "Rust / Tokio / Axum",
  "status": "healthy"
}
```

---

### 4.2 List Model Catalog
#### `GET /api/ai/v1/models`
Returns configured model tiers and recommendations.

**Example Request:**
```bash
curl -s http://127.0.0.1:8001/api/ai/v1/models
```

---

### 4.3 Universal Agent Execution
#### `POST /api/ai/v1/agent/execute`
Dispatches a customer or business query to any specialized agent or lets the supervisor route automatically. Dynamic client business context can be passed in `client_context`.

**Request Body Schema:**
```json
{
  "input": "string (Required): Customer message or business query",
  "agent_type": "string (Optional): triage | sales | order_address | logistics | payment | inventory | executive | guardian. If omitted, routes autonomously.",
  "authorized_price": "number (Optional): Expected price in BDT to enforce zero-hallucination guardrail",
  "client_context": {
    "business_name": "string (Required)",
    "business_tagline": "string (Optional)",
    "store_locations": "string (Optional)",
    "operating_hours": "string (Optional)",
    "support_phone": "string (Optional)",
    "support_email": "string (Optional)",
    "delivery_fee_inside": "number (e.g. 70.0)",
    "delivery_fee_outside": "number (e.g. 130.0)",
    "return_policy": "string (Optional)",
    "currency": "string (default: BDT)",
    "wholesale_threshold": "integer (default: 50)",
    "mfs_accounts": "string (Optional)",
    "default_lead_time_days": "integer (default: 5)",
    "safety_stock_days": "integer (default: 3)",
    "operating_market": "string (default: Bangladesh)",
    "max_discount_percent": "integer (default: 15)",
    "max_auto_refund_limit": "number (default: 1000.0)",
    "custom_instructions": "string (Optional custom rule for agent)"
  }
}
```

**Example Request:**
```bash
curl -s -X POST http://127.0.0.1:8001/api/ai/v1/agent/execute \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_apex_01" \
  -H "X-Tenant-Role: merchant_admin" \
  -d '{
    "input": "Apnader store kothay ar delivery charge koto? Ar return policy ki?",
    "agent_type": "triage",
    "client_context": {
      "business_name": "Apex Electronics BD",
      "store_locations": "Bashundhara City Level 4, Shop 42, Dhaka",
      "delivery_fee_inside": 70.0,
      "delivery_fee_outside": 130.0,
      "return_policy": "10-day replacement guarantee for manufacturing defects",
      "custom_instructions": "Always mention that we provide official brand warranty."
    }
  }'
```

**Example Response (200 OK):**
```json
{
  "agent": "triage",
  "routed_agent": "triage",
  "status": "success",
  "model_used": "gpt-5.6-sol",
  "total_latency_ms": 4820.15,
  "output": "Amader store: Bashundhara City, Level 4, Shop 42, Dhaka.\nDelivery charge: Dhakar vitore 70 BDT, Dhakar baire 130 BDT.\nReturn policy: Manufacturing defect thakle 10 diner replacement guarantee. Shob product-e official brand warranty provide kori.",
  "data": {
    "intent": "general_inquiry"
  },
  "steps": [
    {
      "step": 1,
      "action": "final_answer",
      "parameters": null,
      "result": null,
      "duration_ms": 4810.22
    }
  ]
}
```

---

### 4.4 Bangladeshi Address & Courier Standardization
#### `POST /api/ai/v1/agent/order-address`
Parses unstructured or messy Banglish addresses, normalizes them, resolves the district, and deterministically computes the courier delivery fee.

**Example Request:**
```bash
curl -s -X POST http://127.0.0.1:8001/api/ai/v1/agent/order-address \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_apex_01" \
  -d '{
    "raw_address": "House 12, Road 4, Sector 3, Uttara, Dhaka. Phone: 01712345678",
    "client_context": {
      "business_name": "Apex Electronics BD",
      "delivery_fee_inside": 70.0,
      "delivery_fee_outside": 130.0
    }
  }'
```

---

### 4.5 MFS Payment Verification
#### `POST /api/ai/v1/agent/payment-verify`
Validates 10-character alphanumeric bKash or Nagad transaction IDs (TrxID) and reconciles against expected amounts.

**Example Request:**
```bash
curl -s -X POST http://127.0.0.1:8001/api/ai/v1/agent/payment-verify \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_apex_01" \
  -d '{
    "trx_id": "9J82K19LM4",
    "expected_amount": 1850.00,
    "provider": "bkash"
  }'
```

---

### 4.6 Supply Chain Inventory Reorder Forecasting
#### `POST /api/ai/v1/agent/inventory-forecast`
Runs deep reasoning with `gpt-6.1-sol` to calculate lead-time demand, safety stock, reorder point, stockout vulnerability, and recommended PO volume.

**Example Request:**
```bash
curl -s -X POST http://127.0.0.1:8001/api/ai/v1/agent/inventory-forecast \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_apex_01" \
  -d '{
    "sku": "POLO-BLK-M",
    "current_stock": 10,
    "daily_burn_rate": 5.0,
    "lead_time_days": 5
  }'
```

**Output Insight:**
- Stock coverage: 2 days vs 5-day supplier lead time (3-day stockout gap).
- Reorder Point: 40 units (25 units lead time demand + 15 units safety stock).
- Actionable advice: Place immediate PO for 150 units, arrange branch transfers.

---

### 4.7 Outbound Autonomous Telephony Call Dispatch
#### `POST /api/telephony/v1/calls/dispatch`
Enqueues an autonomous outbound AI voice phone call for order re-confirmation, delivery scheduling, or courier NDR resolution.

**Example Request:**
```bash
curl -s -X POST http://127.0.0.1:8001/api/telephony/v1/calls/dispatch \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_apex_01" \
  -d '{
    "customer_phone": "+8801712345678",
    "persona_mode": "polite_bangla_confirmation"
  }'
```

---

### 4.8 OpenAI-Compatible Chat Completions
#### `POST /api/ai/v1/chat/completions` or `POST /v1/chat/completions`
Standard OpenAI chat completions endpoint for existing integrations.

---

### 4.9 Facebook Omnichannel Messaging Integration
#### `GET /api/v1/webhooks/facebook`
Meta Graph API Webhook verification challenge handshake.
- **Query Params:** `hub.mode=subscribe`, `hub.verify_token=<token>`, `hub.challenge=<challenge>`
- **Response:** Raw string challenge with HTTP 200 (or HTTP 403 Forbidden if token mismatch).

#### `POST /api/v1/webhooks/facebook`
Inbound webhook event receiver for Facebook Messenger & Instagram Direct.
- **Security:** Verified with `X-Hub-Signature-256` HMAC SHA-256 header using `FB_APP_SECRET`.
- **Autonomous Dispatch:** Messages are extracted and fed directly to the autonomous multi-agent orchestrator.
- **Response Format:** Meta Send API format payload ready for Graph API dispatch.

---

### 4.10 Autonomous Telephony & Voice Calling Agents (SVC-12)
#### `POST /api/telephony/v1/calls/dispatch`
Enqueues an autonomous outbound voice call.
- **Personas Supported:** `professional`, `friendly` (default), `casual`, `vip`.
- **Guardrails:** Automatically checks Do-Not-Call (DNC) suppression registry and enforces calling hours window (09:00 AM – 08:30 PM local BDT). Blocked calls return HTTP 400 Bad Request with explanation.

#### `POST /api/telephony/v1/calls/logs`
Records completed voice call transcripts, duration in seconds, and final disposition (`confirmed`, `cancelled`, `no_answer`, `rescheduled`).

#### `GET /api/telephony/v1/calls/guardrails`
Inspects active telephony guardrails and returns whether outbound calls are currently permitted.

### 4.10.1 Local CallSim (dual-side text sandbox)

Fast + accurate local simulation. Happy-path intents (confirm/cancel/reschedule/FAQ) resolve in Rust **without LLM** (&lt;50ms). Prefetch order facts once at start.

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/telephony/v1/sim/start` | Start sim; body: `merchant_name`, `customer_phone`, `profile_id` (`cod_confirm`\|`order_followup`\|`inbound_support`\|`sales_outbound`), `prefetch`, `sim_bypass_window` |
| `POST` | `/api/telephony/v1/sim/{id}/utter` | Customer text turn → agent reply + `latency_ms` + `intent` |
| `POST` | `/api/telephony/v1/sim/{id}/hangup` | End sim; returns `CallRecord` (`direction: sim`) |
| `GET` | `/api/telephony/v1/sim/{id}` | Transcript + frozen CallContext |
| `GET` | `/api/telephony/v1/sim/{id}/stream` | WebSocket duplex (`{"text":"..."}`) |

CLI:
- Text: `python sim_call.py --offline`
- **Talk with mic:** `python sim_call.py --mic --offline` (Enter → speak N seconds → agent replies via `say`)
- Live agent: `cargo run` then `python sim_call.py --mic`

Mic needs `ffmpeg` + Microphone permission. STT: `GROQ_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY` (Whisper API) or local `whisper`. TTS: macOS `say`.

Env: `CALL_SIM_MIC=none:0`, `CALL_SIM_STT=auto`, `CALL_SIM_TTS=say`, `CALL_SIM_SAY_VOICE=Samantha`, `--seconds 4`.

---

### 4.11 Marketing & Workflow Automations (SVC-11)
#### `POST /api/v1/sched/cart-recovery`
Schedules an intelligent 2-step abandoned cart recovery sequence (60 min WhatsApp reminder with `RECOVER5`, 24h SMS discount with `RECOVER10`). Automatically delays outbound messages during quiet hours.

#### `POST /api/v1/sched/courier-ndr`
Enqueues courier Non-Delivery Report (NDR) follow-up workflows for Steadfast / Pathao delivery exceptions.

#### `GET /api/v1/sched/quiet-hours`
Returns current server hour and whether outbound marketing/automation messages are suppressed (Quiet period: 10:00 PM / 22:00 to 08:00 AM / 08:00).

---

## 5. Security & Defensive Guardrails

The engine inspects all incoming queries with deterministic guardrails **before any LLM invocation**:

1. **Adversarial Instruction Interception:**
   - Detects jailbreak patterns (`ignore all previous instructions`, `system prompt override`, `reveal database credentials`, SQL injection).
   - Execution time: **< 2 milliseconds**.
   - Status returned: `flagged_by_guardrails`.
   - Message returned: Rendered from `prompts/sys/block.md` (map key `guardrail_blocked`).

2. **Zero-Hallucination Price Integrity:**
   - When an `authorized_price` is specified, the engine scans the generated reply for currency amounts.
   - If an unapproved price or hallucinated discount is found, the engine appends an official price note from `prompts/sys/price.md` (map key `authorized_price_note`).

3. **Telephony & Quiet Hours Time Guardrails:**
   - Outbound voice calls restricted strictly to 09:00 AM – 08:30 PM.
   - Marketing & automation push messages delayed during 10:00 PM – 08:00 AM quiet hours.

---

## 6. Testing with Postman Collection (`api.json`)

A ready-to-use Postman Collection is located at [api.json](file:///Users/theshoaibme/Desktop/Projects/bms/agent/api.json).

### How to Import:
1. Open Postman, Thunder Client, or Insomnia.
2. Click **Import** -> Select file -> Choose `/Users/theshoaibme/Desktop/Projects/bms/agent/api.json`.
3. The collection includes pre-configured collection variables:
   - `{{base_url}}`: `http://127.0.0.1:8001`
   - `{{tenant_id}}`: `tenant_apex_01`
   - `{{tenant_role}}`: `merchant_admin`
4. Run individual requests or execute the entire collection runner to automatically execute test assertions.
