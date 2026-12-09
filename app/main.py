import asyncio
import uuid
from fastapi import FastAPI
from fastapi.responses import FileResponse,StreamingResponse
from app.rules import evaluate_fast_rules
from app.schemas import RefundRequest,TriageDecision,DecisionStatus
from app.store import OrderStore

app=FastAPI(title="Real-Time Order & Refund Triage Engine")
store=OrderStore()
subscribers:list[asyncio.Queue[str]]=[]

async def _broadcast_event(decision:TriageDecision)->None:
    """Push every new decision to all open live dashboard tabs."""
    payload=decision.model_dump_json()
    for queue in list(subscribers):
        await queue.put(payload)

@app.get("/")
async def serve_dashboard():
    """Serve the live operator dashboard"""
    return FileResponse("app/static/index.html")

@app.get("/health")
async def health_check():
    return {"status":"ok","orders_loaded":len(store.orders)}

@app.post("/refund-request",response_model=TriageDecision)
async def submit_refund_request(request:RefundRequest):
    existing=store.get_decision_by_key(request.idempotency_key)
    if existing is not None:
        return existing
    trace_id=f"tr-{uuid.uuid4().hex[:8]}"
    order=store.get_order(request.order_id)

    decision=evaluate_fast_rules(trace_id=trace_id,request=request,order=order)

    if decision is None:
        decision=TriageDecision(
            trace_id=trace_id,
            idempotency_key=request.idempotency_key,
            order_id=request.order_id,
            approved_amount_inr=0.0,
            decision=DecisionStatus.HUMAN_REVIEW,
            cited_rules=['POL-02'],
            confidence=0.5,
            reasoning="Passed fast rules; queued for LangGraph policy reasoning",
            handled_by="FAST_RULE",
            latency_ms=1
        )

    store.save_decision(decision)
    await _broadcast_event(decision)
    return decision

@app.get("/stream")
async def stream_decisions():
    """Server-Sent Events(SSE) endpoint that keeps an open live pipe to the browser"""
    queue:asyncio.Queue[str]=asyncio.Queue()
    subscribers.append(queue)

    async def event_generator():
        try:
            while True:
                data =await queue.get()
                yield f"data:{data}\n\n"

        except asyncio.CancelledError:
            subscribers.remove(queue)

    return StreamingResponse(event_generator(),media_type="text/event-stream")
 
    