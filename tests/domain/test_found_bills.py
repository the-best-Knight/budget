"""Finding bills: which charges repeat, and what to leave alone. No database."""
from datetime import date

from app.domain.found_bills import find, store_key

TODAY = date(2026, 12, 27)


def buy(name, amount, *days, account=1, category=None):
    return [{"date": d, "description": name, "amount": amount if isinstance(amount, int) else amount[i], "account_id": account,
             "category_id": category} for i, d in enumerate(days)]


def look(*groups, bills=(), subs=(), dismissed=(), today=TODAY):
    rows = [dict(p, id=n) for n, p in enumerate((p for g in groups for p in g), start=1)]
    return find(rows, list(bills), list(subs), set(dismissed), today)


NETFLIX = buy("NETFLIX.COM 8812", 1599, "2026-10-09", "2026-11-09", "2026-12-09", category=4)


def test_the_parts_of_a_name_that_change_are_dropped():
    assert store_key("SPOTIFY P2A9F3C #12") == "spotify" and store_key("Trader Joe\u2019s #441") == "trader joes"


def test_three_monthly_charges_are_found():
    [f] = look(NETFLIX)
    assert (f["every"], f["amount"], f["count"], f["due_day"], f["next_date"]) == ("month", 1599, 3, 9, "2027-01-09")
    assert (f["account_id"], f["category_id"], f["varies"], f["last_date"]) == (1, 4, False, "2026-12-09")


def test_two_charges_are_not_enough():
    assert look(NETFLIX[1:]) == []


def test_a_power_bill_can_change_price():
    [f] = look(buy("DUKE ENERGY", [9120, 13480, 11050], "2026-10-12", "2026-11-12", "2026-12-14"))
    assert f["varies"] and f["amount"] == 11050 and f["due_day"] == 12 and f["next_date"] == "2027-01-12"


def test_a_subscription_stands_out_at_a_store_with_other_purchases():
    prime = buy("Amazon", 1499, "2026-10-03", "2026-11-03", "2026-12-03")
    rest = buy("Amazon", [4210, 899, 6120, 2350], "2026-10-05", "2026-10-21", "2026-11-14", "2026-12-20")
    [f] = look(prime, rest)
    assert f["amount"] == 1499 and f["count"] == 3


def test_groceries_every_saturday_are_not_a_bill():
    assert look(buy("Kroger", [8120, 6410, 9975, 7050, 8840], "2026-11-28", "2026-12-05", "2026-12-12", "2026-12-19", "2026-12-26")) == []


def test_lunch_about_once_a_month_is_not_a_bill():
    assert look(buy("Chipotle", [1800, 2210, 2572], "2026-10-20", "2026-11-14", "2026-12-20")) == []       # any day of the month
    assert look(buy("Chipotle", [1500, 1800, 2210, 2572], "2026-10-02", "2026-10-20", "2026-11-20", "2026-12-20")) == []   # and in between


def test_weekly_needs_four_at_the_same_price():
    days = ["2026-12-04", "2026-12-11", "2026-12-18", "2026-12-25"]
    assert look(buy("Cleaner", 6000, *days[1:])) == []
    [f] = look(buy("Cleaner", 6000, *days))
    assert f["every"] == "week" and f["next_date"] == "2027-01-01"


def test_every_three_months():
    [f] = look(buy("Water District", 8700, "2026-05-15", "2026-08-15", "2026-11-15"))
    assert f["every"] == "quarter" and f["next_date"] == "2027-02-15"


def test_a_canceled_one_is_left_alone():
    assert look(buy("Old gym", 3500, "2026-07-05", "2026-08-05", "2026-09-05")) == []


def test_the_next_charge_is_never_one_that_already_happened():
    [f] = look(buy("Rent portal", 145000, "2026-10-31", "2026-11-30", "2026-12-26"), today=date(2026, 12, 27))   # paid early
    assert f["next_date"] > "2027-01-15"
    [f] = look(buy("Cloud", 299, "2026-09-25", "2026-10-25", "2026-11-25"))   # December's isn't in yet: start from January, not the past
    assert f["next_date"] == "2027-01-25"
    [f] = look(buy("Cloud", 299, "2026-09-27", "2026-10-27", "2026-11-27"))   # due today
    assert f["next_date"] == "2026-12-27"


def test_what_is_already_in_the_app_is_not_suggested():
    assert look(NETFLIX, subs=[{"name": "Netflix", "amount": 1299, "every": "month"}]) == []        # by name, at an old price
    assert look(NETFLIX, subs=[{"name": "Streaming", "amount": 1599, "every": "month"}]) == []     # by price
    assert look(NETFLIX, bills=[{"name": "TV", "amount": 1599, "due_day": 11}]) == []              # by price and day
    assert len(look(NETFLIX, bills=[{"name": "TV", "amount": 1599, "due_day": 24}])) == 1


def test_a_no_is_remembered_by_store_and_rhythm():
    [f] = look(NETFLIX)
    assert look(NETFLIX, dismissed=[f["key"]]) == []


def test_refunds_and_nameless_rows_are_ignored():
    assert look(buy("Store credit", -500, "2026-10-09", "2026-11-09", "2026-12-09"), buy("12345", 500, "2026-10-09", "2026-11-09", "2026-12-09")) == []


def test_the_five_biggest_come_first():
    many = [buy(f"Service {c}", 1000 + 100 * i, "2026-10-09", "2026-11-09", "2026-12-09") for i, c in enumerate("abcdefg")]
    assert [f["amount"] for f in look(*many)] == [1600, 1500, 1400, 1300, 1200]
