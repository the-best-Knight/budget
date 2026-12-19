"""Coming up shows expected paychecks for the next 30 days, including next month's, and leaves
out ones already logged."""
from datetime import date, timedelta
from pathlib import Path


def test_next_months_payday_is_in_pay_soon(client):
    today = date.today()
    nxt = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    r = client.post("/api/incomes", json={"name": "Job", "amount": 150000, "schedule": "monthly", "day1": 1})
    assert r.status_code in (200, 201), r.text
    s = client.get("/api/state", params={"month": today.strftime("%Y-%m")}).json()
    soon = [p["date"] for p in s["pay_soon"] if p["name"] == "Job"]
    if (nxt - today).days <= 30:
        assert nxt.isoformat() in soon                       # next month's payday counts
    assert all(today.isoformat() <= d <= (today + timedelta(days=30)).isoformat() for d in soon)
    assert all(p["amount"] == 150000 for p in s["pay_soon"])


def test_logged_payday_is_not_coming_up(client):
    today = date.today()
    r = client.post("/api/incomes", json={"name": "Job", "amount": 150000, "schedule": "monthly", "day1": min(today.day, 28)})
    inc = r.json()["id"]
    day = today.replace(day=min(today.day, 28))
    if day < today:
        return   # payday already passed this month; nothing to log ahead
    assert client.post("/api/payday", json={"income_id": inc, "payday": day.isoformat(), "amount": 150000}).status_code == 200
    s = client.get("/api/state", params={"month": today.strftime("%Y-%m")}).json()
    assert day.isoformat() not in [p["date"] for p in s["pay_soon"]]


def test_coming_up_reads_pay_soon():
    js = (Path(__file__).parent.parent / "app" / "static" / "js" / "03-overview.js").read_text()
    assert "(S.pay_soon || S.paydays || []).forEach" in js
