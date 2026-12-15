"""Cash conservation and idempotent reservations for segregated currency pools."""

from datetime import datetime

from t1fx.domain import Bucket, OpeningCash, Posting


class Ledger:
    def __init__(
        self,
        opening: tuple[OpeningCash, ...],
        *,
        initial_bridge_outstanding: dict[Bucket, int] | None = None,
        bridge_capacity: dict[Bucket, int] | None = None,
    ):
        self.opening = {item.bucket: item.amount_minor for item in opening}
        if len(self.opening) != len(opening):
            raise ValueError("Duplicate opening cash bucket")
        self.balances = dict(self.opening)
        self.reservations: dict[str, tuple[Bucket, int]] = {}
        self.postings: dict[str, Posting] = {}
        self._operations: dict[str, tuple] = {}
        self.initial_bridge_outstanding: dict[Bucket, int] = {}
        for bucket, amount in (initial_bridge_outstanding or {}).items():
            if type(amount) is not int or amount < 0:
                raise ValueError("Initial bridge outstanding must be a nonnegative integer")
            if amount > 0:
                self.initial_bridge_outstanding[bucket] = amount
        self.bridge_capacity: dict[Bucket, int] = {}
        for bucket, cap in (bridge_capacity or {}).items():
            if type(cap) is not int or cap < 0:
                raise ValueError("Bridge capacity must be a nonnegative integer")
            if self.initial_bridge_outstanding.get(bucket, 0) > cap:
                raise ValueError("Initial unpaid bridge draw exceeds bridge capacity")
            self.bridge_capacity[bucket] = cap
        self.bridge_outstanding: dict[Bucket, int] = dict(self.initial_bridge_outstanding)
        self._bridge_operations: dict[str, tuple] = {}

    def available_bridge_capacity(self, bucket: Bucket) -> int | None:
        if bucket not in self.bridge_capacity:
            return None
        return self.bridge_capacity[bucket] - self.bridge_outstanding.get(bucket, 0)

    def draw_bridge(self, draw_id: str, bucket: Bucket, amount_minor: int, at: datetime) -> bool:
        if type(amount_minor) is not int or amount_minor <= 0:
            raise ValueError("Bridge draw amount must be a positive integer")
        identity = ("DRAW", bucket, amount_minor)
        if draw_id in self._bridge_operations:
            if self._bridge_operations[draw_id] != identity:
                raise ValueError("Bridge draw ID reused with different terms")
            return False
        available = self.available_bridge_capacity(bucket)
        if available is not None and amount_minor > available:
            raise ValueError("Bridge capacity exceeded")
        self.post(
            Posting(
                posting_id=draw_id,
                bucket=bucket,
                amount_minor=amount_minor,
                effective_at=at,
                available_at=at,
                kind="BRIDGE_DRAW",
                source_ref="policy",
            )
        )
        self.bridge_outstanding[bucket] = self.bridge_outstanding.get(bucket, 0) + amount_minor
        self._bridge_operations[draw_id] = identity
        return True

    def repay_bridge(
        self, repayment_id: str, bucket: Bucket, at: datetime, *, buffer_minor: int = 0
    ) -> int:
        if repayment_id in self._bridge_operations:
            previous = self._bridge_operations[repayment_id]
            if previous[:2] != ("REPAY", bucket):
                raise ValueError("Repayment ID reused with different bucket")
            return 0
        owed = self.bridge_outstanding.get(bucket, 0)
        repayable = min(max(self.free(bucket) - buffer_minor, 0), owed)
        if repayable <= 0:
            return 0
        self.post(
            Posting(
                posting_id=repayment_id,
                bucket=bucket,
                amount_minor=-repayable,
                effective_at=at,
                available_at=at,
                kind="BRIDGE_REPAYMENT",
                source_ref="policy",
            )
        )
        self.bridge_outstanding[bucket] = owed - repayable
        self._bridge_operations[repayment_id] = ("REPAY", bucket, repayable)
        return repayable

    def free(self, bucket: Bucket) -> int:
        reserved = sum(amount for b, amount in self.reservations.values() if b == bucket)
        return self.balances.get(bucket, 0) - reserved

    def post(self, posting: Posting) -> bool:
        previous = self.postings.get(posting.posting_id)
        if previous is not None:
            if previous != posting:
                raise ValueError("Idempotency key reused for a different posting")
            return False
        if self.free(posting.bucket) + posting.amount_minor < 0:
            raise ValueError("Posting would spend unavailable/reserved cash")
        self.balances[posting.bucket] = self.balances.get(posting.bucket, 0) + posting.amount_minor
        self.postings[posting.posting_id] = posting
        return True

    def reserve(self, reservation_id: str, bucket: Bucket, amount_minor: int) -> bool:
        if type(amount_minor) is not int or amount_minor <= 0:
            raise ValueError("Reservation amount must be a positive integer")
        identity = (bucket, amount_minor)
        if reservation_id in self._operations:
            if self._operations[reservation_id] != identity:
                raise ValueError("Reservation ID reused with different terms")
            return False
        if self.free(bucket) < amount_minor:
            raise ValueError("Insufficient unreserved cash")
        self.reservations[reservation_id] = identity
        self._operations[reservation_id] = identity
        return True

    def settle(self, reservation_id: str, at: datetime) -> bool:
        posting_id = f"settle:{reservation_id}"
        if posting_id in self.postings:
            return False
        if reservation_id not in self.reservations:
            raise ValueError("Unknown active reservation")
        bucket, amount = self.reservations[reservation_id]
        posting = Posting(
            posting_id=posting_id,
            bucket=bucket,
            amount_minor=-amount,
            effective_at=at,
            available_at=at,
            kind="SETTLEMENT",
            source_ref=reservation_id,
        )
        del self.reservations[reservation_id]
        try:
            self.post(posting)
        except Exception:
            self.reservations[reservation_id] = (bucket, amount)
            raise
        return True

    def assert_conserved(self) -> None:
        expected = dict(self.opening)
        expected_bridge = dict(self.initial_bridge_outstanding)
        for posting in self.postings.values():
            expected[posting.bucket] = expected.get(posting.bucket, 0) + posting.amount_minor
            if posting.kind in ("BRIDGE_DRAW", "BRIDGE_REPAYMENT"):
                expected_bridge[posting.bucket] = (
                    expected_bridge.get(posting.bucket, 0) + posting.amount_minor
                )
        for bucket in set(self.opening) | set(self.balances):
            if expected.get(bucket, 0) != self.balances[bucket] or self.free(bucket) < 0:
                raise AssertionError(f"Cash invariant failed for {bucket.key}")
        for bucket in (
            set(expected_bridge) | set(self.bridge_outstanding) | set(self.bridge_capacity)
        ):
            actual = self.bridge_outstanding.get(bucket, 0)
            if expected_bridge.get(bucket, 0) != actual or actual < 0:
                raise AssertionError(f"Bridge invariant failed for {bucket.key}")
            if bucket in self.bridge_capacity and actual > self.bridge_capacity[bucket]:
                raise AssertionError(f"Bridge capacity exceeded for {bucket.key}")
