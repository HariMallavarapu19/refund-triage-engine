# Real-Time E-Commerce Order & Refund Triage Engine

A low-latency, hybrid AI refund triage service built with **FastAPI**, **LangGraph**, **SQLite**, and **Server-Sent Events (SSE)**. It combines deterministic fast-path rule filtering with a stateful 3-node LangGraph policy workflow and a live operator monitoring dashboard.

---

## Architecture Overview

```text
Client / Traffic Simulator
        │
        ▼  POST /refund-request (JSON + idempotency_key)
┌───────────────────────────────────────────────────────────┐
│ 1. FastAPI Boundary & Pydantic Validation (app/schemas.py)│
└───────────────────────────┬───────────────────────────────┘
                            ▼
┌───────────────────────────────────────────────────────────┐
│ 2. SQLite Idempotency Ledger (app/store.py -> triage.db)  │
│    └─ Duplicate idempotency_key? Return cached trace_id   │
└───────────────────────────┬───────────────────────────────┘
                            ▼
┌───────────────────────────────────────────────────────────┐
│ 3. Deterministic Fast-Rule Filter (app/rules.py)          │
│    └─ Resolves POL-01, POL-03, POL-05, POL-06, POL-08     │
│       in < 1 ms without invoking the graph                │
└───────────────────────────┬───────────────────────────────┘
                            ▼ (Nuanced claims: promo caps, delays)
┌───────────────────────────────────────────────────────────┐
│ 4. 3-Node LangGraph Workflow (app/graph.py)               │
│    [router] ─► [policy_checker (LLM + fallback)] ─►       │
│                [verifier (hard INR 5,000 & paid cap)]     │
└───────────────────────────┬───────────────────────────────┘
                            ▼
┌───────────────────────────────────────────────────────────┐
│ 5. Persist Decision & Broadcast via SSE (GET /stream)     │
│    └─ Live updates pushed to app/static/index.html        │
└───────────────────────────────────────────────────────────┘