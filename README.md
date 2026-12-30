# Real-Time Refund Triage Engine

A real-time order and refund triage backend API built with **FastAPI**, **Pydantic**, **LangGraph**, **Gemini structured outputs**, **SQLite**, and **Server-Sent Events (SSE)**. It handles incoming refund requests with idempotency, resolves clear-cut cases via deterministic fast rules (< 1 ms), routes nuanced claims through a 3-node LangGraph workflow with a hard INR 5,000 auto-approval cap, and broadcasts live decisions to a real-time monitoring dashboard[cite: 3, 5].

![Live Refund Triage Monitor](docs/live-dashboard.png)

## Key Benchmarks (Locust 2.48.0)
- **25 concurrent users** | **1,709 total requests**
- **0% failure rate**
- **41 ms median response time**

## Architecture Overview

```text
Client / Traffic Simulator
   │
   ▼ POST /refund-request (JSON + idempotency_key)
┌─────────────────────────────────────────────────────────┐
│ 1. FastAPI Boundary & Pydantic Validation (app/schemas) │
└─────────────────────────────────────────────────────────┘
   │
   ▼
┌─────────────────────────────────────────────────────────┐
│ 2. SQLite Idempotency Ledger (app/store.py → triage.db) │
│    └─ Duplicate idempotency_key? Return cached trace_id │
└─────────────────────────────────────────────────────────┘
   │
   ▼
┌─────────────────────────────────────────────────────────┐
│ 3. Deterministic Fast-Rule Filter (app/rules.py)        │
│    └─ Resolves POL-01, POL-03, POL-05, POL-06, POL-08   │
│       in < 1 ms without invoking the graph              │
└─────────────────────────────────────────────────────────┘
   │
   ▼ (Nuanced claims: promo caps, delays)
┌─────────────────────────────────────────────────────────┐
│ 4. 3-Node LangGraph Workflow (app/graph.py)             │
│    [router] → [policy_checker (LLM + fallback)] →       │
│               [verifier (hard INR 5,000 & paid cap)]    │
└─────────────────────────────────────────────────────────┘
   │
   ▼
┌─────────────────────────────────────────────────────────┐
│ 5. Persist Decision & Broadcast via SSE (GET /stream)   │
│    └─ Live updates pushed to app/static/index.html      │
└─────────────────────────────────────────────────────────┘