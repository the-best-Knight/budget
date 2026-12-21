"""Safe to spend: what checking can spend until the next payday. Checking now, less checking bills and
subscriptions due before payday, this pay period's share of planned savings and this month's card
spending that counts. Card purchases that don't count (savings covers them) aren't taken off."""
from datetime import date

from app import plan

KINDS = {1: "checking", 2: "credit"}
PAY = [{"name": "Pay", "amount": 200000, "schedule": "semimonthly", "day1": 1, "day2": 15}]
RENT = [{"name": "Rent", "amount": 150000, "due_day": 3, "account_id": 1},
        {"name": "Phone", "amount": 8000, "due_day": 20, "account_id": 1}]


def _fc(now, today, bills=RENT, incomes=PAY):
    fc = plan.forecast(now, today, incomes, bills, [], KINDS, days=30)
    fc["now"] = now
    return fc


def test_counts_down_to_the_next_payday():
    today = date(2026, 12, 16)   # next pay Jan 1: Phone (20th) is before it, Rent (Jan 3) after
    s = plan.safe_to_spend(_fc(120000, today), today, 0, [])
    assert s["until"] == "2027-01-01" and s["payday"]
    assert [(x["name"], x["amount"]) for x in s["lines"]] == [("Checking now", 120000), ("Phone", -8000)]
    assert s["amount"] == 112000 and s["days"] == 16 and s["per_day"] == 7000


def test_savings_share_and_cards():
    today = date(2026, 12, 2)   # pays on the 15th and Jan 1: Dec has one more payday after this period
    cards = [{"name": "USAA card", "amount": 15631}, {"name": "Paid off", "amount": 0}]
    s = plan.safe_to_spend(_fc(300000, today), today, 40000, cards)
    names = {x["name"]: x for x in s["lines"]}
    assert names["Rent"]["amount"] == -150000
    assert names["Planned savings"]["amount"] == -20000   # half: this period and the one from the 15th
    assert names["USAA card"]["amount"] == -15631 and "Paid off" not in names
    assert s["amount"] == 300000 - 150000 - 20000 - 15631


def test_no_payday_counts_to_month_end_and_goes_negative():
    today = date(2026, 12, 18)   # Phone on the 20th, then nothing until the month ends
    s = plan.safe_to_spend(_fc(5000, today, incomes=[]), today, 0, [])
    assert s["until"] == "2026-12-31" and not s["payday"] and s["days"] == 14
    assert s["amount"] == 5000 - 8000 and s["per_day"] == 0   # over: no daily amount


def test_state_has_it_once_checking_is_in(client):
    a = {x["kind"]: x["id"] for x in client.get("/api/state").json()["accounts"]}
    assert client.get("/api/state").json()["safe"] is None   # no checking balance yet
    month = date.today().strftime("%Y-%m")
    cats = {c["name"]: c["id"] for c in client.get("/api/state").json()["categories"]}
    client.post(f"/api/checkin/{month}", json={"checking": 250000, "savings": [], "cards": []})
    for desc, amount, cat in (("Car rental", 44369, cats["Not spending"]), ("Dinner", 8000, None)):
        assert client.post("/api/transactions", json={"date": date.today().isoformat(), "description": desc, "amount": amount,
                                                      "account_id": a["credit"], "category_id": cat}).status_code == 201
    safe = client.get("/api/state").json()["safe"]
    card = [x for x in safe["lines"] if x["kind"] == "card"]
    assert [x["amount"] for x in card] == [-8000]   # dinner; the rental is savings' to pay
    assert safe["amount"] == sum(x["amount"] for x in safe["lines"])
    assert client.get("/api/state?month=2020-01").json()["safe"] is None   # another month: not shown
    # paying the card (rental from savings, dinner from checking) leaves nothing for checking to pay twice
    for amount, src in ((44369, a["emergency"]), (8000, None)):
        client.post("/api/payments", json={"account_id": a["credit"], "date": date.today().isoformat(), "amount": amount, "from_id": src})
    assert not [x for x in client.get("/api/state").json()["safe"]["lines"] if x["kind"] == "card"]


def test_page_has_it_under_the_balance_card():
    from pathlib import Path
    static = Path(__file__).parent.parent / "app" / "static"
    html, css = (static / "index.html").read_text(), (static / "app.css").read_text()
    view = html.split('id="view-overview"', 1)[1]
    assert view.index('id="hero"') < view.index('id="safe"') < view.index('class="ov-pills"')
    assert 'id="safeBtn" aria-expanded="false" aria-controls="safeLines"' in html
    assert ".safe-number," in css.split("body.privacy:not(.revealed) :is(", 1)[1].split(")", 1)[0]   # blurred in privacy mode
