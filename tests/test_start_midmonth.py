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
