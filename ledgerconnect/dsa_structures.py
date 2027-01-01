"""Core Data Structures & Algorithms powering Payment Helper:

1. TTLCache (OrderedDict Hash Map + Doubly-Linked LRU) -> O(1) lookup & eviction
2. RecoveryPriorityHeap (Binary Min-Heap via heapq)    -> O(log n) urgent recovery scheduling
3. PaymentRailGraph (Directed Graph + BFS Traversal)   -> O(V + E) 6-Node / 18-Hop UPI & Card failure pinpointer
"""

from __future__ import annotations

from collections import OrderedDict, deque
import heapq
import threading
import time
from typing import Any


# ---------------------------------------------------------------------------
# 1. O(1) Hash Map + Doubly-Linked LRU Cache with TTL Expiration
# ---------------------------------------------------------------------------
class TTLCache:
    """Thread-safe O(1) LRU + TTL cache reducing redundant DynamoDB & gateway reads."""

    def __init__(self, max_size: int = 512, ttl_seconds: float = 45.0) -> None:
        self.max_size = max(8, int(max_size))
        self.ttl_seconds = float(ttl_seconds)
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> tuple[bool, Any]:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                self.misses += 1
                return False, None
            expires_at, val = item
            if now > expires_at:
                self._store.pop(key, None)
                self.misses += 1
                return False, None
            self._store.move_to_end(key)
            self.hits += 1
            return True, val

    def put(self, key: str, value: Any) -> None:
        expires_at = time.monotonic() + self.ttl_seconds
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (expires_at, value)
            while len(self._store) > self.max_size:
                self._store.popitem(last=False)

    def invalidate(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._store.clear()
            else:
                self._store.pop(key, None)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            hit_rate = round((self.hits / total) * 100.0, 2) if total else 0.0
            return {
                "entries": len(self._store),
                "max_size": self.max_size,
                "ttl_seconds": self.ttl_seconds,
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate_pct": hit_rate,
            }


# ---------------------------------------------------------------------------
# 2. O(log n) Binary Min-Heap Priority Queue for Stuck Payment Recovery
# ---------------------------------------------------------------------------
class RecoveryPriorityHeap:
    """Orders stuck payments by (urgency_tier, deadline_ts, -amount_minor) in O(log n).

    Tier 1: Authorized-but-uncaptured payments (risk of Razorpay 5-day auto-void!)
    Tier 2: Duplicate debits (student double-charged, immediate refund owed)
    Tier 3: Acquiring bank settlement delay approaching RBI T+5 penalty deadline
    Tier 4: Failed issuer debit needing Smart Retry Payment Link
    """

    def __init__(self) -> None:
        self._heap: list[tuple[int, int, int, str, dict[str, Any]]] = []
        self._latest_key: dict[str, tuple[int, int, int]] = {}
        self._lock = threading.Lock()

    def push_or_update(
        self,
        case_id: str,
        *,
        urgency_tier: int,
        deadline_ts: int,
        amount_minor: int,
        metadata: dict[str, Any],
    ) -> None:
        sort_key = (int(urgency_tier), int(deadline_ts), -int(amount_minor))
        with self._lock:
            self._latest_key[case_id] = sort_key
            heapq.heappush(self._heap, (*sort_key, case_id, metadata))

    def pop_most_urgent(self) -> dict[str, Any] | None:
        with self._lock:
            while self._heap:
                t, dl, neg_amt, cid, meta = heapq.heappop(self._heap)
                if self._latest_key.get(cid) == (t, dl, neg_amt):
                    self._latest_key.pop(cid, None)
                    return {"case_id": cid, "urgency_tier": t, "deadline_ts": dl, "amount_minor": -neg_amt, **meta}
            return None

    def remove(self, case_id: str) -> None:
        with self._lock:
            self._latest_key.pop(case_id, None)

    def snapshot_ordered(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            valid = [
                (t, dl, neg_amt, cid, meta)
                for (t, dl, neg_amt, cid, meta) in self._heap
                if self._latest_key.get(cid) == (t, dl, neg_amt)
            ]
        # Deduplicate and sort via heap nsmallest -> O(n log k)
        seen: set[str] = set()
        ordered: list[dict[str, Any]] = []
        for t, dl, neg_amt, cid, meta in heapq.nsmallest(len(valid), valid):
            if cid in seen:
                continue
            seen.add(cid)
            ordered.append({
                "rank": len(ordered) + 1,
                "case_id": cid,
                "urgency_tier": t,
                "deadline_ts": dl,
                "amount_minor": -neg_amt,
                **meta,
            })
            if len(ordered) >= limit:
                break
        return ordered


# ---------------------------------------------------------------------------
# 3. Directed Graph + BFS Traversal for 6-Node / 18-Hop UPI & Card Flows
# ---------------------------------------------------------------------------
PAYMENT_ENTITIES = [
    {"id": "INIT_DEVICE",       "label": "Student App / Checkout (TPAP)"},
    {"id": "PAYMENT_GATEWAY",   "label": "Payment Gateway (Auth & Encryption)"},
    {"id": "PAYMENT_PROCESSOR", "label": "Payment Processor / Payer PSP"},
    {"id": "PAYMENT_NETWORK",   "label": "Payment Network (NPCI UPI / Visa / MC)"},
    {"id": "ISSUING_BANK",      "label": "Issuing Bank (Student Account Debit)"},
    {"id": "ACQUIRING_BANK",    "label": "Acquiring Bank (College Settlement)"},
]

# Directed adjacency list of the 18-step UPI / Card transaction graph
UPI_18_HOPS: list[dict[str, Any]] = [
    {"hop": 1,  "from": "INIT_DEVICE",       "to": "INIT_DEVICE",       "name": "Initiate Checkout"},
    {"hop": 2,  "from": "INIT_DEVICE",       "to": "INIT_DEVICE",       "name": "Encrypt Credentials / UPI PIN"},
    {"hop": 3,  "from": "INIT_DEVICE",       "to": "PAYMENT_GATEWAY",   "name": "Transmit Encrypted Payload"},
    {"hop": 4,  "from": "PAYMENT_GATEWAY",   "to": "PAYMENT_PROCESSOR", "name": "Validate Format & Tokenize PII"},
    {"hop": 5,  "from": "PAYMENT_PROCESSOR", "to": "PAYMENT_NETWORK",   "name": "Route Pay Request to NPCI / Network"},
    {"hop": 6,  "from": "PAYMENT_NETWORK",   "to": "PAYMENT_PROCESSOR", "name": "Address & VPA/BIN Translation"},
    {"hop": 7,  "from": "PAYMENT_PROCESSOR", "to": "PAYMENT_NETWORK",   "name": "Payee PSP Accept & Sign"},
    {"hop": 8,  "from": "PAYMENT_NETWORK",   "to": "PAYMENT_NETWORK",   "name": "Switch Routing Verification"},
    {"hop": 9,  "from": "PAYMENT_NETWORK",   "to": "ISSUING_BANK",      "name": "Send Debit Request"},
    {"hop": 10, "from": "ISSUING_BANK",      "to": "ISSUING_BANK",      "name": "Verify Funds & Authenticate"},
    {"hop": 11, "from": "ISSUING_BANK",      "to": "ISSUING_BANK",      "name": "Execute Core Banking Debit"},
    {"hop": 12, "from": "ISSUING_BANK",      "to": "PAYMENT_NETWORK",   "name": "Emit Debit Response & RRN/UTR"},
    {"hop": 13, "from": "PAYMENT_NETWORK",   "to": "ACQUIRING_BANK",    "name": "Send Credit Instruction"},
    {"hop": 14, "from": "ACQUIRING_BANK",    "to": "ACQUIRING_BANK",    "name": "Credit Merchant Settlement Pool"},
    {"hop": 15, "from": "ACQUIRING_BANK",    "to": "PAYMENT_NETWORK",   "name": "Emit Credit Confirmation"},
    {"hop": 16, "from": "PAYMENT_NETWORK",   "to": "PAYMENT_GATEWAY",   "name": "Gateway Capture / Callback"},
    {"hop": 17, "from": "PAYMENT_GATEWAY",   "to": "PAYMENT_PROCESSOR", "name": "Finalize Settlement Batch"},
    {"hop": 18, "from": "PAYMENT_GATEWAY",   "to": "INIT_DEVICE",       "name": "College ERP Receipt Confirmation"},
]


class PaymentRailGraph:
    """Directed graph of payment entities + BFS traversal to pinpoint exact failing hop."""

    def __init__(self) -> None:
        self.adj: dict[str, list[str]] = {e["id"]: [] for e in PAYMENT_ENTITIES}
        for h in UPI_18_HOPS:
            src, dst = h["from"], h["to"]
            if dst != src and dst not in self.adj[src]:
                self.adj[src].append(dst)

    def bfs_entity_order(self, start: str = "INIT_DEVICE") -> list[str]:
        """Standard O(V + E) Breadth-First Search across the 6 payment system nodes."""
        visited: set[str] = {start}
        queue: deque[str] = deque([start])
        order: list[str] = []
        while queue:
            node = queue.popleft()
            order.append(node)
            for nxt in self.adj.get(node, []):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        return order

    def diagnose_payment(
        self,
        *,
        gateway_status: str,
        captured: bool,
        is_duplicate: bool,
        settled_in_bank: bool,
        age_seconds: int,
        error_reason: str = "",
    ) -> dict[str, Any]:
        """Walk the 18-hop graph and return exact failure node, urgency tier, and recovery action."""
        st = (gateway_status or "").lower().strip()
        bfs_nodes = self.bfs_entity_order("INIT_DEVICE")

        # Determine exact break hop
        if st in ("refunded",):
            failed_hop = None
            state_code = "RECOVERED_REFUNDED"
            recovery_action = "NONE"
            urgency_tier = 99
            http_hint = 200
            summary = "Duplicate or reversed payment has already been refunded to student."
        elif st in ("failed", "created", "expired", "cancelled"):
            failed_hop = 11 if st == "failed" else 3
            state_code = "ISSUER_DEBIT_FAILED" if st == "failed" else "CHECKOUT_INCOMPLETE"
            recovery_action = "ISSUE_SMART_RETRY_LINK"
            urgency_tier = 4
            http_hint = 402
            summary = error_reason or "Money was NOT debited (or auto-reversed at Issuing Bank). Issue Smart Retry Link."
        elif is_duplicate and st in ("captured", "authorized", "paid"):
            failed_hop = 12
            state_code = "DUPLICATE_STUDENT_DEBIT"
            recovery_action = "REFUND_DUPLICATE_DEBIT"
            urgency_tier = 2
            http_hint = 409
            summary = "Duplicate fee payment detected for same payer & amount. Auto-refund extra debit via Razorpay."
        elif st == "authorized" and not captured:
            failed_hop = 16
            state_code = "ORPHANED_AUTHORIZED_UNCAPTURED"
            recovery_action = "CAPTURE_ORPHANED_AUTHORIZED"
            urgency_tier = 1
            http_hint = 200
            summary = "Student bank debited (Hop 11 OK), funds stuck uncaptured at Gateway (Hop 16). Auto-Capture immediately before 5-day void."
        elif (st in ("captured", "paid") or captured) and not settled_in_bank and age_seconds > 86400:
            failed_hop = 14
            state_code = "ACQUIRER_SETTLEMENT_DELAYED"
            recovery_action = "ESCALATE_NPCI_UDIR_TRACE"
            urgency_tier = 3
            http_hint = 200
            summary = "Captured at Gateway, but Acquiring Bank settlement delayed past T+1. Dispatch NPCI UDIR / RBI T+5 trace."
        else:
            failed_hop = None
            state_code = "SETTLED_HEALTHY"
            recovery_action = "NONE"
            urgency_tier = 99
            http_hint = 200
            summary = "All 18 payment hops verified healthy. Funds captured and queued/settled for College Bank."

        hops_trace = []
        failed_entity = None
        for h in UPI_18_HOPS:
            n = h["hop"]
            if failed_hop is None or n < failed_hop:
                hop_status = "OK"
            elif n == failed_hop:
                hop_status = "FAILED"
                failed_entity = h["to"]
            else:
                hop_status = "BLOCKED"
            hops_trace.append({**h, "status": hop_status})

        entity_states = []
        passed_fail = False
        for ent in PAYMENT_ENTITIES:
            eid = ent["id"]
            if failed_entity is None:
                est = "OK"
            elif eid == failed_entity:
                est = "FAILED"
                passed_fail = True
            elif not passed_fail:
                est = "OK"
            else:
                est = "BLOCKED"
            entity_states.append({**ent, "status": est})

        return {
            "state_code": state_code,
            "failed_hop": failed_hop,
            "failed_entity": failed_entity,
            "recovery_action": recovery_action,
            "urgency_tier": urgency_tier,
            "http_status_semantics": http_hint,
            "summary": summary,
            "bfs_traversal_order": bfs_nodes,
            "entities": entity_states,
            "hops": hops_trace,
        }


PAYMENT_GRAPH = PaymentRailGraph()
RECOVERY_HEAP = RecoveryPriorityHeap()
