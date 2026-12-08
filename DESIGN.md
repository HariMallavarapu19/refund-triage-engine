# Real-Time Order & Refund Triage Engine — Design Doc

## 1. Problem Statement
E-commerce support teams face sudden refund spikes (flash-sale delays, damaged batches).
Calling an LLM synchronously on every request causes high latency, wasted token spend,
and dangerous failure modes like duplicate refunds or policy-breaking prompt injections.

## 2. Requirements
- **F1 (Ingestion):** Accept live refund requests via `POST /refund-request`, validate fields, and return a `trace_id`.
- **F2 (Policy Grounding):** Evaluate every claim against `data/orders.json` and `data/policy.md`, citing exact rule IDs (`POL-01` to `POL-08`).
- **F3 (Safety Gate):** Route any refund strictly greater than INR 5,000, low-confidence case, or suspected prompt injection to `HUMAN_REVIEW`.
- **NF1 (Idempotency):** Guarantee zero duplicate refunds when the same `idempotency_key` arrives multiple times.
- **NF2 (Latency & Scale):** Handle routine/duplicate checks in under 50ms (no LLM); keep full AI triage p95 under 3s and survive a 200-request burst without crashing.

## 3. High-Level Design (4-Step Flow)
1. **Producer (`simulator.py` / Locust):** Fires steady live events or sudden bursts to `POST /refund-request`.
2. **Front Door (`FastAPI` + `schemas.py`):** Validates payload, checks idempotency ledger, and applies fast deterministic pre-rules (missing order, already refunded, expired window).
3. **Stateful Reasoning (`LangGraph`):** Complex requests run `Router -> Policy Checker -> Decision & Safety Verifier`, producing a strict `TriageDecision`.
4. **Storage & Live Push (`SQLite/PostgreSQL` + `SSE`):** Persists the audited record and pushes status changes live to the operator dashboard.

## 4. Core Data Contracts (LLD)
- `RefundRequest` (Input): `idempotency_key`, `order_id`, `customer_id`, `reason_category`, `customer_message`, `requested_amount_inr`.
- `OrderRecord` (Ground Truth): `order_id`, `status`, `category`, `paid_amount_inr`, `mrp_inr`, `promo_applied`, `delivered_date`, `expected_delivery_date`, `already_refunded`.
- `TriageDecision` (Output): `trace_id`, `idempotency_key`, `order_id`, `decision` (`APPROVE` | `REJECT` | `HUMAN_REVIEW`), `approved_amount_inr`, `cited_rules`, `confidence`, `reasoning`, `handled_by` (`FAST_RULE` | `LLM_GRAPH`).

## 5. Failure Boundaries & Evolution Plan
- **v1 (Days 3-9):** Synchronous slice + strict schemas + idempotency + `pytest` + 30-case eval suite.
- **v2 (Days 10-12):** Break v1 with 200-request Locust burst -> add Redis cache, async worker queue, exponential backoff, and Dead-Letter Queue -> record before/after benchmarks.