from datetime import datetime,date,timezone
from typing import Literal,Optional,TypedDict
from pydantic import BaseModel,ConfigDict,Field
from enum import Enum

class ReasonCategory(str,Enum):
    DAMAGED="damaged"
    LATE_DELIVERY="late_delivery"
    WRONG_ITEM="wrong_item"
    CHANGED_MIND="changed_mind"
    MISSING_PARTS='"missing_parts'
    OTHER="other"

class DecisionStatus(str,Enum):
    APPROVE="APPROVE"
    REJECT="REJECT"
    HUMAN_REVIEW="HUMAN_REVIEW"

class RefundRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    idempotency_key:str=Field(...,min_length=6,max_length=64)
    order_id:str=Field(...,min_length=3,max_length=64)
    customer_id:str=Field(...,min_length=3,max_length=32)
    reason_category:ReasonCategory
    customer_message:str=Field(...,min_length=5,max_length=1000)
    requested_amount_inr:float=Field(...,gt=0)

class OrderRecord(BaseModel):
    """Ground-truth order record loaded from data/orders.json"""
    order_id:str
    customer_id:str
    item_name:str
    category:Literal[
        "electronics",
        "apparel",
        "home_kitchen",
        "perishables",
        "digital_gift_card",
        "personal_care_opened"
    ]
    status:Literal["delivered","in_transit","processing","cancelled"]
    mrp_inr:float=Field(...,gt=0)
    paid_amount_inr:float=Field(...,gt=0)
    promo_applied:Optional[str]=None
    order_date:date
    expected_delivery_date:date
    delivered_date:Optional[date]=None
    already_refunded:bool=False

class TriageDecision(BaseModel):
    trace_id:str
    idempotency_key:str
    order_id:str
    decision:DecisionStatus
    approved_amount_inr:float=Field(...,ge=0)
    cited_rules:list[str]=Field(...,min_length=1)
    confidence:float=Field(...,ge=0.0,le=1.0)
    reasoning:str=Field(...,min_length=10,max_length=500)
    handled_by:Literal["FAST_RULE","LLM_GRAPH"]
    latency_ms:int=Field(...,ge=0)
    created_at:datetime=Field(default_factory=lambda:datetime.now(timezone.utc))

class TriageGraphState(TypedDict,total=False):
    """Internal state passed between Langgraph nodes"""
    trace_id:str
    request:RefundRequest
    order:Optional[OrderRecord]
    route:Literal['standard_policy',"high_risk_check","injection_suspected"]
    matched_rules:list[str]
    preliminary_decision:DecisionStatus
    preliminary_amount_inr:float
    confidence:float
    reasoning:str
    final_decision:TriageDecision





    

