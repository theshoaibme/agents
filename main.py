import logging
import time
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from client import llm_client
from config import settings
from agents.orchestrator import orchestrator
from tools.registry import tool_registry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("bms.agent")

app = FastAPI(
    title="BMS Dedicated AI & Autonomous Agents Server",
    description="Autonomous Business Agents & Model Router for BMS powered by AgentRouter",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request & Response Schemas
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    tenant_id: str = Field(..., description="Tenant organization ID")
    messages: List[ChatMessage] = Field(..., description="Conversation messages")
    model: Optional[str] = Field(None, description="Model to use (defaults to MODEL_FAST)")
    system: Optional[str] = Field(None, description="Optional system prompt")
    temperature: Optional[float] = 0.7


class AgentExecuteRequest(BaseModel):
    tenant_id: str = Field(..., description="Tenant organization ID")
    input: str = Field(..., description="Customer or business query to process")
    agent_type: Optional[str] = Field(None, description="triage, sales, order_address, logistics, payment, inventory, executive, guardian")
    context: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional context parameters")


class AddressParseRequest(BaseModel):
    tenant_id: str
    raw_address: str
    customer_phone: Optional[str] = None


class PaymentVerifyRequest(BaseModel):
    tenant_id: str
    trx_id: str
    expected_amount: Optional[float] = None
    provider: Optional[str] = "bkash"


class InventoryForecastRequest(BaseModel):
    tenant_id: str
    sku: str
    current_stock: int
    daily_burn_rate: float
    lead_time_days: Optional[int] = 5


class CallDispatchRequest(BaseModel):
    tenant_id: str
    customer_phone: str
    campaign_type: str = "cod_confirmation"
    persona_mode: str = "friendly"
    context: Dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Core Endpoints
# ---------------------------------------------------------------------------

@app.get("/")
async def root():
    return {
        "service": "BMS Dedicated AI & Autonomous Agents Server",
        "status": "online",
        "version": "2.0.0",
        "timestamp": time.time()
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "gateway": "agentrouter.org",
        "active_models": {
            "tier_1_fast": settings.MODEL_FAST,
            "tier_2_standard": settings.MODEL_STANDARD,
            "tier_3_reasoning": settings.MODEL_REASONING
        },
        "registered_agents": list(orchestrator.agents.keys()),
        "registered_tools": list(tool_registry.get_schemas().keys()),
    }


@app.get("/api/ai/v1/models")
async def get_models():
    """
    Returns verified working models configured in the BMS agent system.
    """
    return {
        "models": [
            {
                "id": settings.MODEL_FAST,
                "tier": "Tier 1: High-Speed Triage & Logistics",
                "status": "active",
                "recommended_for": ["Triage", "Logistics Tracking", "Safety Guardian"]
            },
            {
                "id": settings.MODEL_STANDARD,
                "tier": "Tier 2: Structured Execution & Extraction",
                "status": "active",
                "recommended_for": ["Consultative Sales", "Address Parsing", "Payment Verification"]
            },
            {
                "id": settings.MODEL_REASONING,
                "tier": "Tier 3: Deep Analytical Reasoning",
                "status": "active",
                "recommended_for": ["Inventory Forecasting", "Executive Morning Briefings"]
            }
        ]
    }


@app.post("/api/ai/v1/chat/completions")
async def chat_completions(req: ChatCompletionRequest):
    """
    OpenAI-compatible chat completion gateway powered by AgentRouter.
    """
    selected_model = req.model or settings.MODEL_FAST
    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    try:
        reply = await llm_client.generate_message(
            model=selected_model,
            messages=messages,
            system=req.system,
            temperature=req.temperature or 0.7
        )
        return {
            "id": f"chatcmpl-{int(time.time())}",
            "tenant_id": req.tenant_id,
            "model": selected_model,
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": reply
                    }
                }
            ]
        }
    except Exception as exc:
        logger.error("Chat completion error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/ai/v1/agent/execute")
async def execute_agent(req: AgentExecuteRequest):
    """
    Executes a task through the Autonomous Agent Orchestrator.
    If agent_type is omitted, the supervisor auto-classifies the intent.
    """
    try:
        context = {**req.context, "tenant_id": req.tenant_id}
        result = await orchestrator.dispatch(
            user_input=req.input,
            agent_type=req.agent_type,
            context=context
        )
        return result
    except Exception as exc:
        logger.error("Agent execution failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/ai/v1/agent/order-address")
async def parse_order_address(req: AddressParseRequest):
    """
    Dedicated endpoint for Agent 3: Order Taking & Address Parsing.
    """
    context = {"tenant_id": req.tenant_id, "customer_phone": req.customer_phone}
    result = await orchestrator.dispatch(
        user_input=req.raw_address,
        agent_type="order_address",
        context=context
    )
    return result


@app.post("/api/ai/v1/agent/payment-verify")
async def verify_payment(req: PaymentVerifyRequest):
    """
    Dedicated endpoint for Agent 5: MFS Payment Verification.
    """
    context = {
        "tenant_id": req.tenant_id,
        "expected_amount": req.expected_amount,
        "provider": req.provider
    }
    query = f"Verify {req.provider} payment with TrxID: {req.trx_id}"
    result = await orchestrator.dispatch(
        user_input=query,
        agent_type="payment",
        context=context
    )
    return result


@app.post("/api/ai/v1/agent/inventory-forecast")
async def forecast_inventory(req: InventoryForecastRequest):
    """
    Dedicated endpoint for Agent 6: Inventory Forecasting & Reorder Point Calculation.
    """
    context = {"tenant_id": req.tenant_id}
    query = (
        f"Analyze inventory for SKU {req.sku}. "
        f"Current stock: {req.current_stock} units. "
        f"Daily burn rate: {req.daily_burn_rate} units/day. "
        f"Supplier lead time: {req.lead_time_days} days. "
        "Recommend reorder necessity and PO quantity."
    )
    result = await orchestrator.dispatch(
        user_input=query,
        agent_type="inventory",
        context=context
    )
    return result


# ---------------------------------------------------------------------------
# Multimodal & Telephony Stubs
# ---------------------------------------------------------------------------

@app.post("/api/telephony/v1/calls/dispatch")
async def dispatch_call(req: CallDispatchRequest):
    return {
        "status": "queued",
        "call_id": f"call_{int(time.time())}",
        "tenant_id": req.tenant_id,
        "customer_phone": req.customer_phone,
        "persona_mode": req.persona_mode,
        "message": f"Outbound call initiated with {req.persona_mode} persona."
    }


@app.post("/api/multimodal/v1/vision/verify-payment")
async def verify_payment_screenshot(file: UploadFile = File(...)):
    return {
        "status": "success",
        "filename": file.filename,
        "extracted_trxid": "BKASH_TRX_92817364",
        "amount": 2450.00,
        "is_verified": True
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=True)
