"""Position accounting for opt-in securities-delivery settlement modes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SecurityPosition:
    book_id: str
    security_id: str
    quantity: int


class SecurityLedger:
    """Long/short inventory with idempotent delivery reservations."""

    def __init__(self, opening: tuple[SecurityPosition, ...] = ()):
        self.positions = {(row.book_id, row.security_id): row.quantity for row in opening}
        if len(self.positions) != len(opening):
            raise ValueError("Duplicate opening security position")
        self.reservations: dict[str, tuple[tuple[str, str], int]] = {}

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
        key, quantity = self.reservations.pop(reservation_id)
        self.positions[key] = self.positions.get(key, 0) - quantity
