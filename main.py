import json
import logging
import time
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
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
    model: Optional[str] = Field(None, description="Optional model or provider/model override")
    provider: Optional[str] = Field(None, description="Optional provider override (agentrouter, gemini, groq, openai_compatible, ollama)")
    customer_id: Optional[str] = Field(None, description="Customer ID for 3-tier memory")
    channel: Optional[str] = Field("messenger", description="Channel: messenger, whatsapp, webchat, voice")
    ref_id: Optional[str] = Field(None, description="Clicked content/message anchor ref_id for O(1) customization")
    context: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Additional context parameters")


class ContentAnchorRequest(BaseModel):
    tenant_id: str
    ref_id: str
    customer_id: Optional[str] = None
    product_id: Optional[str] = None
    title: str = ""
    variant: Dict[str, Any] = Field(default_factory=dict)
    quoted_price: Optional[float] = None
    customization_state: Dict[str, Any] = Field(default_factory=dict)


class CallSessionStartRequest(BaseModel):
    tenant_id: str
    customer_phone: str
    customer_id: Optional[str] = None
    profile_id: str = "cod_confirm"
    direction: str = "outbound"
    order_id: Optional[str] = None
    prefetch: Dict[str, Any] = Field(default_factory=dict)


class CallSessionEndRequest(BaseModel):
    disposition: str = "completed"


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
    Returns all configured multi-model providers & tiers.
    """
    from providers.router import model_router

    return {
        "models": model_router.list_models(),
        "tiers": {
            "tier_1_fast": settings.MODEL_FAST,
            "tier_2_standard": settings.MODEL_STANDARD,
            "tier_3_reasoning": settings.MODEL_REASONING,
            "fast_free": settings.MODEL_FAST_FREE,
        },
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
    Supports multi-model overrides, 3-tier customer memory, and O(1) ref_id anchors.
    """
    try:
        context = {
            **(req.context or {}),
            "tenant_id": req.tenant_id,
            "model": req.model,
            "provider": req.provider,
            "customer_id": req.customer_id,
            "channel": req.channel,
            "ref_id": req.ref_id,
        }
        result = await orchestrator.dispatch(
            user_input=req.input,
            agent_type=req.agent_type,
            context=context
        )
        return result
    except Exception as exc:
        logger.error("Agent execution failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/ai/v1/agent/stream")
async def stream_agent(req: ChatCompletionRequest):
    """SSE token-streaming endpoint for low-latency chat responses."""
    selected_model = req.model or settings.MODEL_FAST
    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    async def event_gen():
        try:
            async for chunk in llm_client.stream_message(
                model=selected_model,
                messages=messages,
                system=req.system,
                temperature=req.temperature or 0.7,
            ):
                yield f"data: {json.dumps({'delta': chunk})}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.get("/api/ai/v1/memory/{customer_id}")
async def get_customer_memory(
    customer_id: str,
    tenant_id: str = "default",
    channel: str = "messenger",
    ref_id: Optional[str] = None,
    query: str = "",
):
    from memory.tiers import get_memory_store

    return get_memory_store().build_lean_context(
        tenant_id=tenant_id,
        customer_id=customer_id,
        query=query,
        channel=channel,
        ref_id=ref_id,
    )


@app.post("/api/ai/v1/memory/anchor")
async def put_content_anchor(req: ContentAnchorRequest):
    from dataclasses import asdict
    from memory.tiers import ContentAnchor, get_memory_store

    anchor = get_memory_store().put_anchor(
        ContentAnchor(
            tenant_id=req.tenant_id,
            ref_id=req.ref_id,
            customer_id=req.customer_id,
            product_id=req.product_id,
            title=req.title,
            variant=req.variant,
            quoted_price=req.quoted_price,
            customization_state=req.customization_state,
        )
    )
    return {"ok": True, "anchor": asdict(anchor)}


@app.post("/api/telephony/v1/calls/session")
async def start_call_session(req: CallSessionStartRequest):
    from dataclasses import asdict
    from voice.session_manager import get_call_session_manager

    s = get_call_session_manager().start_session(
        tenant_id=req.tenant_id,
        customer_phone=req.customer_phone,
        customer_id=req.customer_id,
        profile_id=req.profile_id,
        direction=req.direction,
        order_id=req.order_id,
        prefetch=req.prefetch,
    )
    return {"ok": True, "session": asdict(s)}


@app.get("/api/telephony/v1/calls/session/{session_id}")
async def get_call_session(session_id: str):
    from dataclasses import asdict
    from voice.session_manager import get_call_session_manager

    s = get_call_session_manager().get_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="call session not found")
    return {"ok": True, "session": asdict(s)}


@app.post("/api/telephony/v1/calls/session/{session_id}/end")
async def end_call_session(session_id: str, req: CallSessionEndRequest):
    from dataclasses import asdict
    from voice.session_manager import get_call_session_manager

    s = get_call_session_manager().end_session(session_id, disposition=req.disposition)
    if not s:
        raise HTTPException(status_code=404, detail="call session not found")
    return {"ok": True, "session": asdict(s)}


@app.websocket("/api/telephony/v1/calls/{session_id}/stream")
async def call_session_stream(websocket: WebSocket, session_id: str):
    """Bidirectional session-based voice/text stream with barge-in support."""
    from voice.session_manager import get_call_session_manager

    mgr = get_call_session_manager()
    session = mgr.get_session(session_id)
    await websocket.accept()
    if not session:
        await websocket.send_json({"ok": False, "error": "call session not found"})
        await websocket.close()
        return

    await websocket.send_json({
        "ok": True,
        "session_id": session_id,
        "phase": session.phase,
        "prefetched": bool(session.prefetched_context),
    })
    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                # Binary PCM16/Opus audio chunk hook
                await websocket.send_json({
                    "ok": True,
                    "event": "audio_chunk_ack",
                    "bytes": len(msg["bytes"]),
                })
                continue
            raw_text = msg.get("text") or ""
            try:
                payload = json.loads(raw_text)
            except json.JSONDecodeError:
                payload = {"text": raw_text}
            user_text = str(payload.get("text") or "").strip()
            barge_in = bool(payload.get("barge_in", False))
            if not user_text:
                continue
            mgr.append_turn(session_id, "customer", user_text, barge_in=barge_in)
            res = await orchestrator.dispatch(
                user_input=user_text,
                agent_type="triage",
                context={
                    "tenant_id": session.tenant_id,
                    "customer_id": session.customer_id,
                    "channel": "voice",
                    "call_session_id": session_id,
                },
            )
            reply = str(res.get("output") or res.get("reply") or "")
            mgr.append_turn(session_id, "agent", reply, barge_in=False)
            await websocket.send_json({
                "ok": True,
                "session_id": session_id,
                "reply": reply,
                "barge_in_cleared": barge_in,
            })
    except WebSocketDisconnect:
        pass


@app.post("/api/v1/webhooks/whatsapp")
async def whatsapp_webhook(payload: Dict[str, Any]):
    """Normalized WhatsApp Cloud API webhook ingestion."""
    entries = payload.get("entry") or []
    processed = 0
    replies = []
    for entry in entries:
        for change in entry.get("changes") or []:
            val = change.get("value") or {}
            for m in val.get("messages") or []:
                sender = str(m.get("from") or "")
                text = str((m.get("text") or {}).get("body") or "")
                ref_id = (m.get("context") or {}).get("id")
                if sender and text:
                    res = await orchestrator.dispatch(
                        user_input=text,
                        context={
                            "tenant_id": str(val.get("metadata", {}).get("phone_number_id") or "default"),
                            "customer_id": sender,
                            "channel": "whatsapp",
                            "ref_id": ref_id,
                        },
                    )
                    processed += 1
                    replies.append({"to": sender, "reply": res.get("output") or res.get("reply")})
    return {"status": "received", "processed": processed, "replies": replies}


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
