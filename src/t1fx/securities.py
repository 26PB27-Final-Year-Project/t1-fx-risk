"""Position accounting for opt-in securities-delivery settlement modes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SecurityPosition:
    book_id: str
    security_id: str
    quantity: int


class SecurityLedger:
    """Long/short inventory with idempotent delivery reservations and receipts."""

    def __init__(self, opening: tuple[SecurityPosition, ...] = ()):
        self.opening = {(row.book_id, row.security_id): row.quantity for row in opening}
        if len(self.opening) != len(opening):
            raise ValueError("Duplicate opening security position")
        self.positions = dict(self.opening)
        self.reservations: dict[str, tuple[tuple[str, str], int]] = {}
        self._delivered: dict[str, tuple[tuple[str, str], int]] = {}
        self._received: dict[str, tuple[tuple[str, str], int]] = {}

    def available(self, book_id: str, security_id: str) -> int:
        key = (book_id, security_id)
        return self.positions.get(key, 0) - sum(
            quantity for reserved, quantity in self.reservations.values() if reserved == key
        )

    def reserve_delivery(self, reservation_id: str, book_id: str, security_id: str, quantity: int):
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Security quantity must be a positive integer")
        key, terms = (book_id, security_id), ((book_id, security_id), quantity)
        previous = self.reservations.get(reservation_id)
        if previous is not None:
            if previous != terms:
                raise ValueError("Reservation ID reused with different security terms")
            return False
        if self.available(*key) < quantity:
            raise ValueError("SECURITIES_UNAVAILABLE")
        self.reservations[reservation_id] = terms
        return True

    def settle_delivery(self, reservation_id: str):
        if reservation_id in self._delivered:
            return False
        key, quantity = self.reservations.pop(reservation_id)
        self.positions[key] = self.positions.get(key, 0) - quantity
        self._delivered[reservation_id] = (key, quantity)
        return True

    def receive_delivery(self, receipt_id: str, book_id: str, security_id: str, quantity: int) -> bool:
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Security quantity must be a positive integer")
        terms = ((book_id, security_id), quantity)
        if receipt_id in self._received:
            if self._received[receipt_id] != terms:
                raise ValueError("Receipt ID reused with different security terms")
            return False
        key = (book_id, security_id)
        self.positions[key] = self.positions.get(key, 0) + quantity
        self._received[receipt_id] = terms
        return True

    def assert_conserved(self) -> None:
        expected = dict(self.opening)
        for key, qty in self._delivered.values():
            expected[key] = expected.get(key, 0) - qty
        for key, qty in self._received.values():
            expected[key] = expected.get(key, 0) + qty
        for key in set(self.opening) | set(self.positions) | set(expected):
            if expected.get(key, 0) != self.positions.get(key, 0) or self.available(*key) < 0:
                raise AssertionError(f"Security invariant failed for {key[0]}:{key[1]}")
