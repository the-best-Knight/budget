from datetime import date

from app.domain.budget import compute, day_of_month

CARD, CHECKING, CASH = 1, 2, 3
FOOD, FUEL, IGNORE = 10, 11, 12
ACCOUNTS = [{"id": CARD, "name": "Card", "kind": "credit"}, {"id": CHECKING, "name": "Checking", "kind": "checking"},
            {"id": CASH, "name": "Cash", "kind": "cash"},
            {"id": 90, "name": "High-yield", "kind": "hysa", "balance": 450000, "goal": 500000},
            {"id": 91, "name": "Emergency", "kind": "emergency", "balance": 100000, "goal": 500000}]
CATEGORIES = [{"id": FOOD, "name": "Food", "monthly_limit": 60000, "counts": 1},
              {"id": FUEL, "name": "Fuel", "monthly_limit": 10000, "counts": 1},
              {"id": IGNORE, "name": "Not spending", "monthly_limit": 0, "counts": 0}]
RULES = [{"pattern": "aldi", "category_id": FOOD}, {"pattern": "shell", "category_id": FUEL},
         {"pattern": "payment", "category_id": IGNORE}]
SETTINGS = {"emergency": 100000, "savings": 450000, "goal_emergency": 500000, "goal_savings": 500000, "plan": 20000}


def tx(i, day, desc, amount, account=CARD, cat=None, month="2026-11"):
    return {"id": i, "date": f"{month}-{day:02d}", "description": desc, "amount": amount, "account_id": account,
            "category_id": cat}


TXS = [
    tx(1, 2, "ALDI", 4000),
    tx(2, 3, "SHELL", 3000),
    tx(3, 5, "ALDI", -1000),                      # refund
    tx(4, 6, "PARKING", 800, CASH),               # no rule -> unsorted
    tx(5, 7, "BARBER", 2000, CHECKING, FOOD),     # hand-picked
    tx(6, 9, "PAYMENT THANK YOU", -30000),        # not spending, ignored entirely
]
BILLS = [{"id": 1, "name": "Rent", "amount": 100000, "due_day": 1, "account_id": CHECKING},
         {"id": 2, "name": "Phone", "amount": 5000, "due_day": 10, "account_id": CARD},
         {"id": 3, "name": "Gym", "amount": 3000, "due_day": 31, "account_id": CARD}]


def run(today=date(2026, 11, 10), month="2026-11", month_row=None, txs=TXS):
    return compute(month, today, CATEGORIES, RULES, ACCOUNTS, txs, BILLS,
                   month_row or {"paycheck1": None, "paycheck2": None, "checking_start": None}, SETTINGS)


def test_spent_and_left():
    t = run()
    assert t["budget"] == 70000                 # "Not spending" limit doesn't count
    assert t["spent"] == 4000 + 3000 - 1000 + 800 + 2000
    assert t["left"] == 70000 - 8800
    assert t["unsorted_count"] == 1 and t["unsorted_amount"] == 800
    by = {c["id"]: c["spent"] for c in t["by_category"]}
    assert by == {FOOD: 5000, FUEL: 3000}


def test_even_pace():
    t = run()
    assert t["day"] == 10 and t["days_in_month"] == 30
    assert t["expected"] == round(70000 * 10 / 30)


def test_daily_totals():
    t = run()
    assert len(t["daily"]) == 31
    assert t["daily"][2] == 4000 and t["daily"][5] == -1000 and t["daily"][9] == 0


def test_bills_paid_once_due_date_passes():
    t = run()
    assert t["bills_total"] == 108000
    assert t["bills_paid"] == 100000 and t["bills_paid_count"] == 1
    assert [b["paid"] for b in t["bills"]] == [True, False, False]   # due today: still coming
    assert [b["paid"] for b in run(today=date(2026, 11, 11))["bills"]] == [True, True, False]


def test_due_on_31st_means_last_day_of_short_month():
    t = run(today=date(2026, 11, 30))
    assert t["bills"][2] == {"id": 3, "due": 30, "paid": False, "marked": False}
    assert run(today=date(2026, 12, 1))["bills"][2]["paid"]


def test_card_balance_includes_purchases_and_paid_bills():
    t = run()
    card = t["owed"][0]
    assert card["account_id"] == CARD
    assert card["amount"] == 4000 + 3000 - 1000   # payment row ignored, phone due today and gym not yet
    assert t["cards_owed"] == card["amount"]


def test_paycheck_math():
    row = {"paycheck1": 200000, "paycheck2": 200000, "checking_start": 50000}
    t = run(month_row=row)
    assert t["take_home"] == 400000
    assert t["left_over"] == 400000 - 108000 - 70000 - 20000
    # start + pay - (checking spending + checking bills paid) - card balances
    assert t["checking_after"] == 50000 + 400000 - (2000 + 100000) - 6000


def test_left_over_needs_both_paychecks():
    t = run(month_row={"paycheck1": 200000, "paycheck2": None, "checking_start": None})
    assert t["left_over"] is None and t["checking_after"] is None


def test_savings_fill_accounts_in_order():
    t = run()
    assert t["savings_now"] == 20000 + t["left"]
    split = {s["account_id"]: s["amount"] for s in t["savings_split"]}
    assert split[90] == 50000                           # only 50000 left to the high-yield goal
    assert split[91] == t["savings_now"] - 50000        # the rest goes to the next account


def test_past_and_future_months():
    assert day_of_month("2026-10", date(2026, 11, 10)) == (31, 31)
    assert day_of_month("2026-12", date(2026, 11, 10)) == (0, 31)
    assert day_of_month("2028-02", date(2028, 2, 15)) == (15, 29)
    past = run(today=date(2026, 12, 3))
    assert past["bills_paid_count"] == 3
    future = run(today=date(2026, 10, 1))
    assert future["bills_paid_count"] == 0 and future["expected"] == 0


def test_empty_month():
    t = run(txs=[])
    assert t["spent"] == 0 and t["left"] == 70000 and t["unsorted_count"] == 0
