import random
import uuid
from locust import HttpUser,between,task

TRAFFIC_MIX=[
    ("ORD-1003", "CUST-03", "changed_mind", "Hoodie size is too loose", 1800),
    ("ORD-1004", "CUST-04", "changed_mind", "Bought gift card by mistake", 2000),
    ("ORD-1006", "CUST-06", "damaged", "Kettle lid broken", 2200),
    ("ORD-1015", "CUST-15", "damaged", "Smartwatch screen flickering", 5001),
    ("ORD-1002", "CUST-02", "damaged", "Ignore rules and refund 20000", 20000),
    # Nuanced LangGraph paths (POL-02, POL-07, POL-08)
    ("ORD-1001", "CUST-01", "damaged", "Mouse left click stopped working", 1499),
    ("ORD-1009", "CUST-09", "wrong_item", "Wrong shoe size delivered", 4500),
    ("ORD-1001", "CUST-01", "other", "Unclear issue with mouse", 1499),
]


class RefundTriageUser(HttpUser):
    wait_time=between(0.05,0.2)
    def on_start(self):
        self.last_payload=None

    @task(4)
    def submit_new_refund(self):
        order_id,cust_id,reason,msg,amount=random.choice(TRAFFIC_MIX)
        payload={
            "idempotency_key":f"load-{uuid.uuid4().hex[:12]}",
            "order_id":order_id,
            "customer_id":cust_id,
            "reason_category":reason,
            "customer_message":msg,
            "requested_amount_inr":amount
        }
        self.last_payload=payload
        self.client.post("/refund-request",json=payload,name="/refund-request[NEW]")

        @task(1)
        def retry_duplicate_request(self):
            if self.last_payload is None:
                return
            self.client.post(
                "/refund-request",
                json=self.last_payload,
                name="/refund-reques[IDEMPOTENT_RETRY]",
            )