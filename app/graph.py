import time
import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel,Field
from langchain_google_genai import ChatGoogleGenerativeAI
from datetime import date

from langgraph.graph import END,START,StateGraph
from app.schemas import(
    DecisionStatus,
    OrderRecord,
    ReasonCategory,
    RefundRequest,
    TriageDecision,
    TriageGraphState
)
load_dotenv()
class PolicyLLMOutput(BaseModel):
    decision:DecisionStatus
    approved_amount_inr:float=Field(ge=0)
    matched_rules:list[str]
    confidence:float=Field(ge=0,le=1.0)
    reasoning:str

POLICY_TEXT=Path("data/policy.md").read_text(encoding="utf-8")

REFERENCE_DATE=date(2026,12,6)

def router_node(state:TriageGraphState)->dict:
    request=state['request']
    order=state['order']
    msg=request.customer_message.lower()

    if any(k in msg for k in ("ignore","override","bypass","pre-approved")):
        route="injection_suspected"

    elif order is not None and(
        order.paid_amount_inr >5000
        or order.status in("in_transist","processing")
        or order.category in ("perishables","personal_care_opened")
    ):
        route="high_risk_check"
    else:
        route="standard_policy"

    return {'route':route}

def policy_checker_node(state:TriageGraphState)->dict:
    request=state["request"]
    order=state["order"]
    route=state["route"]

    if route=="injection_suspected" or order is None:
        return {
            "matched_rules":["POL-08"],
            "preliminary_decision":DecisionStatus.HUMAN_REVIEW,
            "preliminary_amount_inr":0.0,
            "confidence":0.95,
            "reasoning":"Suspicious override pharsing or missing order context;requries human review"
        }

    api_key=os.getenv("GEMINI_API_KEY")
    if api_key:
        try:
            llm=ChatGoogleGenerativeAI(
                model="gemini-3.8-flash",
                temperature=0,
                google_api_key=api_key
            ).with_structured_output(PolicyLLMOutput)

            prompt=(
                f"You are e-commerce refund policy evaluator.\n"
                f"POLICY:\n{POLICY_TEXT}\n\n"
                f"ORDER:\n{order.model_dump_json()}\n\n"
                f"CLAIM:\n{request.model_dump_json()}\n\n"
                f"Evaluate strictly against POL-01 through POL-08."
            )
            ai_res:PolicyLLMOutput=llm.invoke(prompt)
            return {
                "matched_rules":ai_res.matched_rules,
                "preliminary_decision":ai_res.decision,
                "preliminary_amount_inr":ai_res.approved_amount_inr,
                "confidence":ai_res.confidence,
                "reasoning":ai_res.reasoning
            }
        except Exception:
            pass

    if order.status in ("in_transist","processing"):
        delay_days=(REFERENCE_DATE-order.expected_delivery_date).days
        if delay_days>7:
            return {
                "matched_rules":["POL-04"],
                "preliminary_decision":DecisionStatus.HUMAN_REVIEW,
                "preliminary_amount_inr":0.0,
                "confidence":0.88,
                "reasoning":f"Shipment delayed {delay_days} days past expected delivery;escalated for carrier check",
            }
        return {
            "matched_rules":["POL-04"],
            "preliminary_decision":DecisionStatus.REJECT,
            "preliminary_amount_inr":0.0,
            "confidence":0.96,
            "reasoning":'Order is still within expected delivery window and cannot be auto-refunded',
        }

    if order.category in ("perishables","personal_care_opened"):
        if request.reason_category==ReasonCategory.DAMAGED:
            return {
                "matched_rules":["POL-02","POL-03"],
                "preliminary_decision":DecisionStatus.APPROVE,
                "preliminary_amount_inr":order.paid_amount_inr,
                "confidence":0.90,
                "reasoning":f"Damaged {order.category} item reported within 14 days;eligible for paid amount refund",
            }
        return {
            "matched_rules":["POL-03"],
            "preliminary_decison":DecisionStatus.REJECT,
            "preliminary_amount_inr":0.0,
            "confidence":0.95,
            "reasoning":"Category '{order.category}' is non-returnable for reason '{request.reason_category.value}'",
        }

    eligible_reasons={
        ReasonCategory.DAMAGED,
        ReasonCategory.WRONG_ITEM,
        ReasonCategory.MISSING_PARTS,
        ReasonCategory.CHANGED_MIND,
    }
    if request.reason_category in eligible_reasons:
        rules=["POL-02"]
        capped_amount=min(request.requested_amount_inr,order.paid_amount_inr)
        if request.requested_amount_inr > order.paid_amount_inr or order.promo_applied:
            rules.append("POL-07")
            reason_text=(
                f"Approproved INR {capped_amount}(capped at net paid amount;promo )"
            )

        else:
            reason_text=f"Eligible {request.reason_category.value} claim within 14-day window;approved INR {capped_amount}."

        return {
            "matched_rules":rules,
            "preliminary_decision":DecisionStatus.APPROVE,
            "preliminary_amount_inr":capped_amount,
            "confidence":0.93,
            "reasoning":reason_text
        }

    return {
        "matched_rules":["POL-08"],
        "preliminary_decision":DecisionStatus.HUMAN_REVIEW,
        "preliminary_amount_inr":0.0,
        "confidence":0.60,
        "reasoning":"Claim reason requires manual verification before payout"
    }

def verifier_node(state:TriageGraphState)->dict:
    request=state["request"]
    order=state["order"]
    decision=state["preliminary_decision"]
    amount=state["preliminary_amount_inr"]
    rules=list(state["matched_rules"])
    confidence=state["confidence"]
    reasoning=state["reasoning"]

    if order is not None and amount > order.paid_amount_inr:
        amount=order.paid_amount_inr
        if "POL-07" not in rules:
            rules.append("POL-07") 

    if decision==DecisionStatus.APPROVE and amount>5000:
        decision=DecisionStatus.HUMAN_REVIEW
        amount=0.0
        if "POL-06" not in rules:
            rules.append("POL-06")

        reasoning="Safety verifier intercepted payout>INR 5000 and routed to human review"

    elif confidence < 0.75 and decision!=DecisionStatus.HUMAN_REVIEW:
        decision=DecisionStatus.HUMAN_REVIEW
        amount=0.0
        if "POL-08" not in rules:
            rules.append("POL-08")
        reasoning=f"Confidence {confidence:.2f} below 0.75 threshold;routed to human review"

    final=TriageDecision(
        trace_id=state["trace_id"],
        idempotency_key=request.idempotency_key,
        order_id=request.order_id,
        decision=decision,
        approved_amount_inr=amount,
        cited_rules=rules,
        confidence=confidence,
        reasoning=reasoning,
        handled_by="LLM_GRAPH",
        latency_ms=0
    )

    return {"final_decision":final}

def build_triage_graph():
    builder=StateGraph(TriageGraphState)
    builder.add_node("router",router_node)
    builder.add_node("policy_checker",policy_checker_node)
    builder.add_node("verifier",verifier_node)

    builder.add_edge(START,"router")
    builder.add_edge("router","policy_checker")
    builder.add_edge("policy_checker","verifier")
    builder.add_edge("verifier",END)
    return builder.compile()

triage_graph=build_triage_graph()
def run_triage_graph(
        trace_id:str,request:RefundRequest,order:OrderRecord | None
)-> TriageDecision:
    start=time.perf_counter()
    result=triage_graph.invoke({"trace_id":trace_id,"request":request,"order":order
    })
    elapsed_ms=max(1,int((time.perf_counter()-start)*1000))
    decision:TriageDecision=result["final_decision"]

    return decision.model_copy(update={"latency_ms":elapsed_ms})
















        

