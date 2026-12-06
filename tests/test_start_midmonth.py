"""Starting partway through a month: what happened before checking was typed in is already in it."""
import datetime as dt

from app import routes_budget


def _on(monkeypatch, day):
    class Today(dt.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, day)
    monkeypatch.setattr(routes_budget, "date", Today)


def test_pay_from_before_checking_was_typed_in_isnt_asked_about(client, monkeypatch):
    _on(monkeypatch, 4)
    client.post("/api/incomes", json={"name": "Pay", "amount": 185000, "schedule": "semimonthly", "day1": 1, "day2": 15})
    assert [p["date"] for p in client.get("/api/state?month=2026-12").json()["pay_due"]] == ["2026-12-01"]
    client.put("/api/plan-prefs", json={"checking_now": 240000, "debt_extra": 0})   # typed in on the 4th
    assert client.get("/api/state?month=2026-12").json()["pay_due"] == []


def test_checking_forecast_counts_purchases_since_it_was_typed_in(client, monkeypatch):
    _on(monkeypatch, 4)
    client.put("/api/plan-prefs", json={"checking_now": 240000, "debt_extra": 0})
    checking = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "checking")
    client.post("/api/transactions", json={"date": "2026-12-04", "description": "Chipotle", "amount": 2350, "account_id": checking["id"]})
    fc = client.get("/api/state?month=2026-12").json()["forecast"]
    assert fc["lowest"]["balance"] == 240000 - 2350


def test_checking_now_counts_pay_and_bills_since_and_the_forecast_starts_today(client, monkeypatch):
    _on(monkeypatch, 4)
    client.put("/api/plan-prefs", json={"checking_now": 240000, "debt_extra": 0})
    checking = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "checking")
    inc = client.post("/api/incomes", json={"name": "Pay", "amount": 185000, "schedule": "semimonthly", "day1": 1, "day2": 15}).json()
    client.post("/api/bills", json={"name": "Rent", "amount": 150000, "due_day": 10, "account_id": checking["id"]})
    client.post("/api/bills", json={"name": "Car insurance", "amount": 9000, "due_day": 18, "account_id": checking["id"]})
    _on(monkeypatch, 18)
    assert client.post("/api/payday", json={"income_id": inc["id"], "payday": "2026-12-15", "amount": 200000}).status_code == 200
    fc = client.get("/api/state?month=2026-12").json()["forecast"]
    assert fc["now"] == 240000 + 200000 - 150000
    assert all(e["date"] >= "2026-12-18" for e in fc["events"])
    assert fc["events"][0]["name"] == "Car insurance"   # due today: still coming
    assert fc["lowest"]["date"] >= "2026-12-18" and fc["before_payday"]["date"] == "2027-01-01"


def test_pay_from_before_you_started_counts_as_the_months_pay(client, monkeypatch):
    _on(monkeypatch, 4)
    checking = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "checking")
    client.post("/api/incomes", json={"name": "Pay", "amount": 185000, "schedule": "semimonthly", "day1": 1, "day2": 15})
    client.post("/api/bills", json={"name": "Rent", "amount": 150000, "due_day": 1, "account_id": checking["id"]})
    client.post("/api/checkin/2026-12", json={"checking": 240000})
    t = client.get("/api/state?month=2026-12").json()["overview"]
    assert t["take_home"] == 185000 and t["income_earlier"] == 185000   # the Dec 1 check paid the Dec 1 rent
    assert t["checking_after"] == 240000                                 # but it's already in the balance


def test_a_bill_due_the_day_you_type_the_balance_isnt_counted_twice(client, monkeypatch):
    _on(monkeypatch, 1)
    checking = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "checking")
    client.post("/api/bills", json={"name": "Rent", "amount": 150000, "due_day": 1, "account_id": checking["id"]})
    client.put("/api/plan-prefs", json={"checking_now": 50000, "debt_extra": 0})   # rent already came out
    fc = client.get("/api/state?month=2026-12").json()["forecast"]
    assert fc["now"] == 50000 and fc["lowest"]["balance"] == 50000


def test_rent_due_the_day_you_type_checking_isnt_taken_again(client, monkeypatch):
    _on(monkeypatch, 1)
    checking = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "checking")
    client.post("/api/bills", json={"name": "Rent", "amount": 150000, "due_day": 1, "account_id": checking["id"]})
    client.post("/api/checkin/2026-12", json={"checking": 50000})   # after rent came out
    _on(monkeypatch, 2)
    assert client.get("/api/state?month=2026-12").json()["overview"]["checking_after"] == 50000


def test_paychecks_still_coming_count_toward_the_month(client, monkeypatch):
    _on(monkeypatch, 4)
    inc = client.post("/api/incomes", json={"name": "Pay", "amount": 100000, "schedule": "semimonthly", "day1": 4, "day2": 18}).json()
    client.put("/api/plan-prefs", json={"checking_now": 50000, "debt_extra": 0})
    client.post("/api/payday", json={"income_id": inc["id"], "payday": "2026-12-04", "amount": 100000})
    t = client.get("/api/state?month=2026-12").json()["overview"]
    assert t["take_home"] == 100000 and t["income_coming"] == 100000
    assert t["left_over"] == 200000 - t["bills_total"] - t["budget"] - client.get("/api/state").json()["settings"]["plan"]
    rep = client.get("/api/reports?month=2026-12").json()["months"]
    assert rep[-1]["take_home"] == 100000   # logged pay shows in Reports


def test_pay_logged_the_day_you_type_checking_isnt_counted_twice(client, monkeypatch):
    _on(monkeypatch, 15)
    inc = client.post("/api/incomes", json={"name": "Pay", "amount": 200000, "schedule": "semimonthly", "day1": 1, "day2": 15}).json()
    client.post("/api/payday", json={"income_id": inc["id"], "payday": "2026-12-15", "amount": 200000})
    client.put("/api/plan-prefs", json={"checking_now": 300000, "debt_extra": 0})   # the bank already shows the paycheck
    _on(monkeypatch, 16)
    assert client.get("/api/state?month=2026-12").json()["forecast"]["now"] == 300000


def test_purchases_saved_before_checking_was_typed_that_day_are_in_it(client, monkeypatch):
    _on(monkeypatch, 4)
    checking = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "checking")
    client.post("/api/transactions", json={"date": "2026-12-04", "description": "Kroger", "amount": 8000, "account_id": checking["id"]})
    client.put("/api/plan-prefs", json={"checking_now": 240000, "debt_extra": 0})   # the bank already took the Kroger trip out
    client.post("/api/transactions", json={"date": "2026-12-04", "description": "Chipotle", "amount": 2350, "account_id": checking["id"]})
    assert client.get("/api/state?month=2026-12").json()["forecast"]["now"] == 240000 - 2350
