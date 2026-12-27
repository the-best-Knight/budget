"""Phone alerts: what's due, what went over, and the words. No database."""
from datetime import date

from app.domain import alerts

RENT, POWER = {"id": 1, "name": "Rent", "amount": 145000, "due_day": 1}, {"id": 2, "name": "Power", "amount": 9120, "due_day": 31}


def test_a_bill_is_flagged_the_day_before_and_across_months():
    [b] = alerts.bills_due([RENT, POWER], {}, date(2026, 12, 31 - 1))
    assert b["name"] == "Power" and b["when"] == "tomorrow"
    got = alerts.bills_due([RENT, POWER], {}, date(2026, 12, 31))
    assert [(b["name"], b["when"], b["key"]) for b in got] == [("Power", "today", "bill:2:2026-12-31"), ("Rent", "tomorrow", "bill:1:2027-01-01")]


def test_the_31st_falls_on_the_last_day_of_a_short_month():
    assert [b["when"] for b in alerts.bills_due([POWER], {}, date(2026, 2, 27))] == ["tomorrow"]


def test_a_bill_marked_paid_is_left_out_only_for_that_month():
    assert alerts.bills_due([RENT], {"2027-01": {1: True}}, date(2026, 12, 31)) == []
    assert len(alerts.bills_due([RENT], {"2026-12": {1: True}, "2027-01": {1: False}}, date(2026, 12, 31))) == 1


def test_only_categories_past_their_limit():
    got = alerts.over([{"id": 5, "name": "Dining", "over": 1240}, {"id": 6, "name": "Fuel", "over": 0}, {"id": 7, "name": "Pets", "over": -5}], "2026-12")
    assert [a["key"] for a in got] == ["over:5:2026-12"]


def test_no_names_or_amounts_unless_asked():
    due = alerts.bills_due([RENT, {**RENT, "id": 3, "name": "HOA", "amount": 5000}], {}, date(2026, 12, 31))
    went = [{"key": "over:5:2026-12", "name": "Dining", "amount": 1240}]
    assert [m["body"] for m in alerts.messages(due, went, False)] == ["2 bills are due tomorrow.", "A category went over the limit this month."]
    assert [m["body"] for m in alerts.messages(due, went, True)] == ["Rent (1,450.00) and HOA (50.00) are due tomorrow.", "Dining (12.40 over) went over the limit this month."]
    assert alerts.messages(due[:1], [], False)[0] == {"body": "A bill is due tomorrow.", "keys": ["bill:1:2027-01-01"]}
    assert alerts.messages([], [], True) == []
