from datetime import date

from app import subs


def S(every, start, amount=1000):
    return {"every": every, "start_date": start, "amount": amount}


def test_monthly_on_the_same_day_and_end_of_short_months():
    assert subs.charges_in(S("month", "2026-01-31"), "2026-02") == [date(2026, 2, 28)]
    assert subs.charges_in(S("month", "2026-01-31"), "2026-03") == [date(2026, 3, 31)]
    assert subs.charges_in(S("month", "2026-05-10"), "2026-04") == []          # before it started


def test_quarterly_and_yearly():
    q = S("quarter", "2026-01-15")
    assert [m for m in ("2026-01", "2026-02", "2026-03", "2026-04", "2026-07") if subs.charges_in(q, m)] == ["2026-01", "2026-04", "2026-07"]
    y = S("year", "2025-07-27")
    assert subs.charges_in(y, "2026-07") == [date(2026, 7, 27)] and subs.charges_in(y, "2026-08") == []


def test_weekly():
    assert subs.charges_in(S("week", "2026-11-02"), "2026-11") == [date(2026, 11, d) for d in (2, 9, 16, 23, 30)]
    assert subs.charges_in(S("week", "2026-11-02"), "2026-12")[0] == date(2026, 12, 7)


def test_next_charge_and_monthly_cost():
    assert subs.next_charge(S("month", "2026-11-01"), date(2026, 11, 30)) == date(2026, 12, 1)
    assert subs.next_charge(S("month", "2026-11-30"), date(2026, 11, 30)) == date(2026, 11, 30)   # today counts
    assert subs.next_charge(S("year", "2026-07-27"), date(2026, 11, 30)) == date(2027, 7, 27)
    assert subs.next_charge(S("week", "2026-11-02"), date(2026, 11, 4)) == date(2026, 11, 9)
    assert subs.per_month(S("year", "2026-01-01", 1200)) == 100 and subs.per_month(S("quarter", "2026-01-01", 300)) == 100


# ---------- the API ----------
def _sub(client, **kw):
    st = client.get("/api/state").json()
    body = {"name": "Streaming", "amount": 1599, "every": "month", "start_date": "2026-01-01",
            "account_id": st["accounts"][0]["id"], "category_id": st["categories"][0]["id"], **kw}
    r = client.post("/api/subscriptions", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _purchases(client, month):
    """What the page shows for the month: it posts the month's charges first, then loads it."""
    assert client.post(f"/api/months/{month}/subscription-charges", json={}).status_code == 200
    return [t for t in client.get(f"/api/state?month={month}").json()["transactions"] if t["description"] == "Streaming"]


def test_loading_a_month_saves_nothing(client):
    _sub(client)
    assert not [t for t in client.get("/api/state?month=2026-10").json()["transactions"] if t["description"] == "Streaming"]
    assert client.post("/api/months/2026-10/subscription-charges", json={}).json() == {"added": 1}
    assert client.post("/api/months/2026-10/subscription-charges", json={}).json() == {"added": 0}
    assert client.post("/api/months/soon/subscription-charges", json={}).status_code == 422


def test_charges_become_purchases_once(client):
    _sub(client)
    first = _purchases(client, "2026-10")
    assert len(first) == 1 and first[0]["date"] == "2026-10-01" and first[0]["amount"] == 1599
    assert len(_purchases(client, "2026-10")) == 1                     # loading again adds nothing


def test_a_deleted_charge_stays_deleted(client):
    _sub(client)
    tx = _purchases(client, "2026-09")[0]
    assert client.request("DELETE", f"/api/transactions/{tx['id']}", json={}).status_code == 200
    assert _purchases(client, "2026-09") == []


def test_paused_and_future_charges_are_not_posted(client):
    _sub(client, active=False)
    assert _purchases(client, "2026-08") == []
    _sub(client, name="Later", start_date="2099-01-01")
    st = client.get("/api/state?month=2099-01").json()
    assert not [t for t in st["transactions"] if t["description"] == "Later"]


def test_subscription_list_has_next_date_and_monthly_cost(client):
    _sub(client, every="year", amount=12000)
    s = client.get("/api/state").json()["subscriptions"][0]
    assert s["per_month"] == 1000 and s["next_date"] and "household_id" not in s


def test_bad_subscription_rejected(client):
    st = client.get("/api/state").json()
    base = {"name": "X", "amount": 1, "every": "month", "start_date": "2026-01-01", "account_id": st["accounts"][0]["id"]}
    assert client.post("/api/subscriptions", json={**base, "every": "daily"}).status_code == 422
    assert client.post("/api/subscriptions", json={**base, "start_date": "soon"}).status_code == 422
    assert client.post("/api/subscriptions", json={**base, "account_id": 99999}).status_code == 404


def test_state_gives_each_subscriptions_dates_in_the_month_shown(client):
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    base = {"amount": 500, "account_id": acct, "category_id": None}
    client.post("/api/subscriptions", json={**base, "name": "Weekly", "every": "week", "start_date": "2026-01-05", "active": True})
    client.post("/api/subscriptions", json={**base, "name": "Monthly", "every": "month", "start_date": "2026-01-31", "active": True})
    client.post("/api/subscriptions", json={**base, "name": "Paused", "every": "month", "start_date": "2026-01-10", "active": False})
    got = {s["name"]: s["month_dates"] for s in client.get("/api/state?month=2026-02").json()["subscriptions"]}
    assert got == {"Weekly": ["2026-02-02", "2026-02-09", "2026-02-16", "2026-02-23"], "Monthly": ["2026-02-28"], "Paused": []}
