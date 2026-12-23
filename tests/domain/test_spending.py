"""Spending rules, with no database or web request."""
import pytest

from app.domain import spending
from app.errors import Conflict, DomainError


def test_a_split_must_add_up_to_the_purchase():
    spending.check_split(5000, [3000, 2000])
    with pytest.raises(DomainError, match="add up to 50.00"):
        spending.check_split(5000, [3000, 1000])


def test_a_refund_split_adds_up_too():
    spending.check_split(-2500, [-2000, -500])


def test_every_part_needs_an_amount():
    with pytest.raises(DomainError, match="Each part needs an amount"):
        spending.check_split(5000, [5000, 0])


def test_one_part_puts_it_back_together():
    spending.check_split(5000, [5000])


def test_a_settled_trip_has_to_be_opened_first():
    spending.check_trip_open(False)
    with pytest.raises(Conflict) as e:
        spending.check_trip_open(True)
    assert e.value.status == 409
