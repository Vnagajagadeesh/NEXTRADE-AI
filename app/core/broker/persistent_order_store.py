"""NEXTRADE AI - Persistent Groww Order Reference Store & Reconciliation Database.

Provides durable, crash-resilient duplicate order protection and uncertain submission tracking:
- Dedicated SQLite database: data/groww_order_intents.db (completely isolated from paper trading DB).
- Enforces strict unique constraints on order_reference_id and idempotency_hash.
- Guarantees zero duplicate order dispatch across server restarts.
- Manages reconciliation states for uncertain network timeouts.
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple, Generator, List
import logging

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "groww_order_intents.db")


class PersistentOrderStore:
    """Thread-safe SQLite store for durable order references and reconciliation states."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or DB_PATH
        if self.db_path != ":memory:":
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        """Initialize order intents table with strict unique constraints."""
        with self._connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS groww_order_intents (
                    order_reference_id TEXT PRIMARY KEY,
                    idempotency_hash TEXT UNIQUE NOT NULL,
                    trading_symbol TEXT NOT NULL,
                    transaction_type TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    limit_price REAL NOT NULL,
                    turnover REAL NOT NULL,
                    total_debit REAL NOT NULL,
                    status TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL,
                    reconciliation_state TEXT DEFAULT 'NONE',
                    broker_order_id TEXT,
                    reconciliation_notes TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_groww_intents_hash ON groww_order_intents(idempotency_hash)
                """
            )
            conn.commit()

    def register_order_intent(
        self,
        order_reference_id: str,
        idempotency_hash: str,
        trading_symbol: str,
        transaction_type: str,
        quantity: int,
        limit_price: float,
        turnover: float,
        total_debit: float,
        status: str = "INTENT_REGISTERED",
    ) -> Tuple[bool, str]:
        """Atomically register a new order intent in SQLite."""
        now_str = datetime.now(timezone.utc).isoformat()
        try:
            with self._connection() as conn:
                conn.execute(
                    """
                    INSERT INTO groww_order_intents (
                        order_reference_id, idempotency_hash, trading_symbol,
                        transaction_type, quantity, limit_price, turnover,
                        total_debit, status, created_at_utc, updated_at_utc,
                        reconciliation_state
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NONE')
                    """,
                    (
                        order_reference_id.strip(),
                        idempotency_hash.strip(),
                        trading_symbol.strip().upper(),
                        transaction_type.strip().upper(),
                        int(quantity),
                        float(limit_price),
                        float(turnover),
                        float(total_debit),
                        status,
                        now_str,
                        now_str,
                    ),
                )
                conn.commit()
            return True, f"Order reference '{order_reference_id}' registered successfully."
        except sqlite3.IntegrityError as e:
            err_msg = str(e)
            if "UNIQUE constraint failed: groww_order_intents.order_reference_id" in err_msg or "PRIMARY KEY" in err_msg:
                return False, f"Persistent Duplicate Blocked: order_reference_id '{order_reference_id}' already exists in database."
            elif "UNIQUE constraint failed: groww_order_intents.idempotency_hash" in err_msg:
                return False, f"Persistent Duplicate Blocked: Identical order intent hash '{idempotency_hash[:16]}...' was already registered."
            return False, f"Integrity error registering order intent: {err_msg}"

    def get_order_intent(self, order_reference_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve existing order intent record by reference ID."""
        with self._connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM groww_order_intents WHERE order_reference_id = ?",
                (order_reference_id.strip(),),
            )
            row = cursor.fetchone()
            if row:
                return dict(row)
        return None

    def get_all_intents(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Retrieve all local order intents ordered by creation time descending."""
        with self._connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM groww_order_intents ORDER BY created_at_utc DESC LIMIT ?",
                (limit,),
            )
            return [dict(r) for r in cursor.fetchall()]

    def update_order_status(
        self,
        order_reference_id: str,
        status: str,
        broker_order_id: Optional[str] = None,
        notes: str = "",
    ) -> bool:
        """Update status and broker reference of an existing order intent."""
        now_str = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                UPDATE groww_order_intents
                SET status = ?,
                    broker_order_id = COALESCE(?, broker_order_id),
                    updated_at_utc = ?,
                    reconciliation_notes = ?
                WHERE order_reference_id = ?
                """,
                (status, broker_order_id, now_str, notes, order_reference_id.strip()),
            )
            conn.commit()
            return cursor.rowcount > 0

    def record_uncertain_submission(
        self,
        order_reference_id: str,
        timeout_notes: str,
    ) -> bool:
        """Mark order intent as UNCERTAIN_TIMEOUT when network drops or request times out."""
        now_str = datetime.now(timezone.utc).isoformat()
        with self._connection() as conn:
            cursor = conn.execute(
                """
                UPDATE groww_order_intents
                SET status = 'UNCERTAIN_TIMEOUT',
                    reconciliation_state = 'PENDING_BROKER_QUERY',
                    updated_at_utc = ?,
                    reconciliation_notes = ?
                WHERE order_reference_id = ?
                """,
                (now_str, timeout_notes, order_reference_id.strip()),
            )
            conn.commit()
            return cursor.rowcount > 0

    def reconcile_uncertain_submission(
        self,
        order_reference_id: str,
        broker_order_id: Optional[str],
        broker_status: Optional[str],
        is_ambiguous: bool = False,
        notes: str = "",
    ) -> Dict[str, Any]:
        """Reconcile an uncertain order against broker status or flag manual review."""
        now_str = datetime.now(timezone.utc).isoformat()
        final_status = "MANUAL_REVIEW_REQUIRED" if is_ambiguous else ("RECONCILED_" + (broker_status or "CONFIRMED"))
        recon_state = "AMBIGUOUS_MANUAL_REVIEW" if is_ambiguous else "RESOLVED"

        with self._connection() as conn:
            conn.execute(
                """
                UPDATE groww_order_intents
                SET status = ?,
                    reconciliation_state = ?,
                    broker_order_id = ?,
                    updated_at_utc = ?,
                    reconciliation_notes = ?
                WHERE order_reference_id = ?
                """,
                (final_status, recon_state, broker_order_id, now_str, notes, order_reference_id.strip()),
            )
            conn.commit()

        return {
            "order_reference_id": order_reference_id,
            "status": final_status,
            "reconciliation_state": recon_state,
            "broker_order_id": broker_order_id,
            "notes": notes,
        }

    def register_manual_ticket(
        self,
        order_reference_id: str,
        idempotency_hash: str,
        trading_symbol: str,
        transaction_type: str,
        quantity: int,
        limit_price: float,
        turnover: float,
        total_debit: float,
        user_notes: str = "",
    ) -> Tuple[bool, str]:
        """Atomically register an assisted manual order ticket in SQLite."""
        now_str = datetime.now(timezone.utc).isoformat()
        try:
            with self._connection() as conn:
                conn.execute(
                    """
                    INSERT INTO groww_order_intents (
                        order_reference_id, idempotency_hash, trading_symbol,
                        transaction_type, quantity, limit_price, turnover,
                        total_debit, status, created_at_utc, updated_at_utc,
                        reconciliation_state, reconciliation_notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'MANUAL_TICKET_GENERATED', ?, ?, 'AWAITING_MANUAL_GROWW_PLACEMENT', ?)
                    """,
                    (
                        order_reference_id.strip(),
                        idempotency_hash.strip(),
                        trading_symbol.strip().upper(),
                        transaction_type.strip().upper(),
                        int(quantity),
                        float(limit_price),
                        float(turnover),
                        float(total_debit),
                        now_str,
                        now_str,
                        user_notes,
                    ),
                )
                conn.commit()
            return True, f"Manual ticket '{order_reference_id}' generated and registered in audit log."
        except sqlite3.IntegrityError as e:
            err_msg = str(e)
            if "UNIQUE constraint failed: groww_order_intents.order_reference_id" in err_msg or "PRIMARY KEY" in err_msg:
                return False, f"Ticket reference '{order_reference_id}' already exists."
            elif "UNIQUE constraint failed: groww_order_intents.idempotency_hash" in err_msg:
                return False, f"Identical ticket intent '{idempotency_hash[:16]}...' was already registered."
            return False, f"Error registering manual ticket: {err_msg}"

    def confirm_manual_order(
        self,
        order_reference_id: str,
        broker_order_id: str,
        broker_status: str = "ACKED",
        is_broker_verified: bool = False,
        notes: str = "",
    ) -> Dict[str, Any]:
        """Record an order ticket with broker verification status.

        Crucial safety distinction:
        - If is_broker_verified is True: status is 'BROKER_CONFIRMED', state is 'VERIFIED_ON_BROKER'.
        - If is_broker_verified is False: status is 'USER_REPORTED_UNVERIFIED', state is 'PENDING_BROKER_VERIFICATION'.
        Never mark an order broker-confirmed solely because a user entered an ID.
        """
        now_str = datetime.now(timezone.utc).isoformat()
        final_status = "BROKER_CONFIRMED" if is_broker_verified else "USER_REPORTED_UNVERIFIED"
        recon_state = "VERIFIED_ON_BROKER" if is_broker_verified else "PENDING_BROKER_VERIFICATION"
        status_note = f"Broker status={broker_status} (verified={is_broker_verified}). {notes}".strip()

        with self._connection() as conn:
            conn.execute(
                """
                UPDATE groww_order_intents
                SET status = ?,
                    reconciliation_state = ?,
                    broker_order_id = ?,
                    updated_at_utc = ?,
                    reconciliation_notes = ?
                WHERE order_reference_id = ?
                """,
                (
                    final_status,
                    recon_state,
                    broker_order_id.strip(),
                    now_str,
                    status_note,
                    order_reference_id.strip(),
                ),
            )
            conn.commit()

        return {
            "order_reference_id": order_reference_id,
            "status": final_status,
            "reconciliation_state": recon_state,
            "broker_order_id": broker_order_id,
            "broker_status": broker_status,
            "is_broker_confirmed": is_broker_verified,
            "notes": status_note,
        }

    def clear_for_testing(self):
        """Helper for isolated unit tests only."""
        with self._connection() as conn:
            conn.execute("DELETE FROM groww_order_intents")
            conn.commit()


# Global singleton instance
persistent_order_store = PersistentOrderStore()
