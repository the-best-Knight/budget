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


def test_only_an_open_empty_trip_can_be_removed():
    spending.check_trip_removable(False, 0)
    with pytest.raises(Conflict, match="still has a purchase"):
        spending.check_trip_removable(False, 1)
    with pytest.raises(Conflict, match="still has 3 purchases"):
        spending.check_trip_removable(False, 3)
    for purchases in (0, 2):
        with pytest.raises(Conflict, match="settled"):
            spending.check_trip_removable(True, purchases)


def test_a_month_with_a_settled_trip_cant_be_removed():
    spending.check_month_removable([])
    with pytest.raises(Conflict, match="money from Dallas, a settled trip"):
        spending.check_month_removable(["Dallas"])
    with pytest.raises(Conflict, match="settled trips: Dallas, Move"):
        spending.check_month_removable(["Dallas", "Move"])


def test_a_change_that_reaches_a_settled_trip_names_it():
    spending.check_settled_trips([], "That import has purchases from")
    with pytest.raises(Conflict, match="purchases from Dallas, a settled trip. Open the trip again first"):
        spending.check_settled_trips(["Dallas"], "That import has purchases from")
    with pytest.raises(Conflict, match="settled trips: Dallas, Move. Open them again first"):
        spending.check_settled_trips(["Dallas", "Move"], "That import has purchases from")


def test_what_settling_added_stays_until_the_trip_is_open():
    spending.check_added_by_settling(None, "income")
    with pytest.raises(Conflict, match="That income was added when Dallas was settled"):
        spending.check_added_by_settling("Dallas", "income")


def test_only_paid_back_is_claimed():
    assert spending.is_claimed("Paid back", 0)
    assert not spending.is_claimed("Paid back", 1) and not spending.is_claimed("Not spending", 0) and not spending.is_claimed(None, True)


def test_settling_a_trip_that_paid_more_than_it_cost_makes_income():
    assert spending.settlement("Dallas TDY", 50000, 42000) == (8000, "Dallas TDY (extra)", None)


def test_settling_a_trip_that_paid_less_leaves_your_own_spending():
    assert spending.settlement("Dallas TDY", 30000, 42000) == (-12000, None, "Dallas TDY (not paid back)")


def test_settling_an_even_trip_adds_nothing():
    assert spending.settlement("Beach", 100, 100) == (0, None, None)


def test_long_trip_names_are_cut_to_fit():
    diff, income, _ = spending.settlement("x" * 80, 2, 1)
    assert income == "x" * 52 + " (extra)"


def test_a_trips_cost_is_the_claimed_part_and_received_is_what_came_in():
    trip = {"purchases": [{"claim": 3000}, {"claim": 2500}], "pays": [{"amount": 4000}, {"amount": 1000}]}
    assert spending.trip_totals(trip) == (5500, 5000)
