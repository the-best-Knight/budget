"""Goal and debt payoff math (app/domain/debts_goals.py). The page shows these numbers as they come."""
from datetime import date

from app.domain import debts_goals as dg

TODAY = date(2026, 12, 25)


def test_a_goal_needs_what_is_left_spread_over_the_months_to_its_due_month_rounded_up():
    assert dg.goal_need({"target": 100000, "saved": 10000, "due": "2027-06"}, TODAY) == 15000
    assert dg.goal_need({"target": 1000, "saved": 0, "due": "2027-03"}, TODAY) == 334
    assert dg.goal_need({"target": 1000, "saved": 0, "due": "2026-10"}, TODAY) == 1000   # past due: one month
    assert dg.goal_need({"target": 1000, "saved": 2000, "due": "2027-03"}, TODAY) == 0
    assert dg.goal_need({"target": 1000, "saved": 0, "due": None}, TODAY) is None
    assert dg.goals_need([{"target": 1000, "saved": 0, "due": "2027-03"}, {"target": 5, "saved": 0, "due": None}], TODAY) == 334


def test_payoff_orders_and_counts_interest():
    debts = [{"name": "Card", "balance": 100000, "apr": 2400, "minimum": 5000},
             {"name": "Car", "balance": 50000, "apr": 600, "minimum": 5000}]
    snow, ava = dg.payoff(debts, 0, "snowball"), dg.payoff(debts, 0, "avalanche")
    assert [d["name"] for d in snow["order"]] == ["Car", "Card"] and [d["name"] for d in ava["order"]] == ["Card", "Car"]
    assert ava["interest"] <= snow["interest"] and ava["months"] and snow["months"]
    assert dg.payoff(debts, 50000, "avalanche")["months"] < ava["months"]


def test_payoff_with_nothing_owed_or_no_way_out():
    assert dg.payoff([{"name": "Done", "balance": 0, "apr": 0, "minimum": 0}], 0, "snowball") is None
    assert dg.payoff([{"name": "Big", "balance": 1_000_000, "apr": 3000, "minimum": 100}], 0, "avalanche")["months"] is None


def test_interest_rounds_half_up_like_the_page_did():
    assert dg._js_round(2.5) == 3 and dg._js_round(3.5) == 4 and dg._js_round(0.49) == 0
