import pytest

from t1fx.securities import SecurityLedger, SecurityPosition


def test_security_delivery_reservation_and_shortfall():
    ledger = SecurityLedger((SecurityPosition("book", "ABC", 10),))
    assert ledger.reserve_delivery("sell-1", "book", "ABC", 6)
    assert ledger.available("book", "ABC") == 4
    with pytest.raises(ValueError, match="SECURITIES_UNAVAILABLE"):
        ledger.reserve_delivery("sell-2", "book", "ABC", 5)
    ledger.settle_delivery("sell-1")
    assert ledger.positions[("book", "ABC")] == 4
