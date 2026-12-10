import json
import sqlite3
from pathlib import Path
from typing import Optional
from app.schemas import OrderRecord, TriageDecision

DATA_PATH = Path("data/orders.json")
DB_PATH = Path("data/triage.db")


class OrderStore:
    """Our shop's record book: looks up orders and prevents duplicate refunds."""

    def __init__(self, data_path: Path = DATA_PATH, db_path: Path = DB_PATH):
        self.orders: dict[str, OrderRecord] = {}
        self.db_path = db_path
        self._load_orders(data_path)
        self._init_db()

    def _load_orders(self, data_path: Path) -> None:
        raw_orders = json.loads(data_path.read_text(encoding="utf-8"))
        for item in raw_orders:
            order = OrderRecord(**item)
            self.orders[order.order_id] = order

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS decisions (
                    idempotency_key TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    payload_json TSEXT NOT NULL
                )
                """
            )

    def get_order(self, order_id: str) -> Optional[OrderRecord]:
        """Step 1 from your drill: check if order_id exists in our records."""
        return self.orders.get(order_id)

    def get_decision_by_key(self, idempotency_key: str) -> Optional[TriageDecision]:
        """Check if we already processed this exact request slip earlier."""
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload_json FROM decisions WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        if not row:
            return None
        return TriageDecision.model_validate_json(row[0])

    def save_decision(self, decision: TriageDecision) -> None:
        """Stamp the receipt ledger so retries never pay twice."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO decisions (idempotency_key, order_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (decision.idempotency_key, decision.order_id, decision.model_dump_json()),
            )

    