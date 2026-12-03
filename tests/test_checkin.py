from datetime import date

from conftest import PASSWORD


def _ids(client):
    return {a["kind"]: a["id"] for a in client.get("/api/state").json()["accounts"]}


def _card(client, month, card):
    return next(c for c in client.get(f"/api/state?month={month}").json()["overview"]["cards"] if c["account_id"] == card)


def test_checkin_sets_every_balance_and_purchases_add_on(client):
    a = _ids(client)
    month = date.today().strftime("%Y-%m")
    client.post("/api/transactions", json={"date": month + "-01", "description": "Gas", "amount": 4000, "account_id": a["credit"]})
    r = client.post(f"/api/checkin/{month}", json={"checking": 250000, "savings": [{"id": a["hysa"], "amount": 900000}],
                                                   "cards": [{"id": a["credit"], "amount": 64000}]})
    assert r.status_code == 200, r.text
    st = client.get(f"/api/state?month={month}").json()
    assert st["settings"]["checking_now"] == 250000 and st["month_values"]["checking_start"] == 250000
    assert next(x for x in st["accounts"] if x["id"] == a["hysa"])["balance"] == 900000
    assert _card(client, month, a["credit"])["owed"] == 64000
    client.post("/api/transactions", json={"date": month + "-01", "description": "Food", "amount": 1500, "account_id": a["credit"]})
    assert _card(client, month, a["credit"])["owed"] == 65500           # new purchases add on from the checked number
    # checking it again with the same numbers changes nothing
    client.post(f"/api/checkin/{month}", json={"cards": [{"id": a["credit"], "amount": 65500}]})
    assert _card(client, month, a["credit"])["owed"] == 65500
    client.post(f"/api/checkin/{month}", json={"cards": [{"id": a["credit"], "amount": 10000}]})   # paid down more than logged
    assert _card(client, month, a["credit"])["owed"] == 10000


def test_any_time_checkin_keeps_the_month_start(client):
    a = _ids(client)
    month = date.today().strftime("%Y-%m")
    client.put(f"/api/months/{month}", json={"checking_start": 100000, "paycheck1": 5000, "paycheck2": None})
    client.post(f"/api/checkin/{month}", json={"checking": 70000})
    st = client.get(f"/api/state?month={month}").json()
    assert st["month_values"] == {"checking_start": 100000, "checking_from": None, "paycheck1": 5000, "paycheck2": None}
    assert st["settings"]["checking_now"] == 70000


def test_checkin_refuses_other_households_and_wrong_kinds(client):
    a = _ids(client)
    month = date.today().strftime("%Y-%m")
    assert client.post(f"/api/checkin/{month}", json={"cards": [{"id": a["hysa"], "amount": 1}]}).status_code == 422
    assert client.post(f"/api/checkin/{month}", json={"savings": [{"id": a["hysa"], "amount": -1}]}).status_code == 422
    client.post("/api/admin/users", json={"username": "other", "password": PASSWORD, "household": "Other", "is_admin": False})
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "other", "password": PASSWORD})
    assert client.post(f"/api/checkin/{month}", json={"cards": [{"id": a["credit"], "amount": 1}]}).status_code == 404


def test_checking_typed_mid_month_is_todays_balance(client):
    """Starting any day: checking typed now is what the bank shows today. Pay and purchases the
    app already has for this month aren't counted again, and new ones move it from there."""
    a = _ids(client)
    month = date.today().strftime("%Y-%m")
    client.put(f"/api/months/{month}", json={"paycheck1": 200000, "paycheck2": None, "checking_start": None})
    assert client.post("/api/transactions", json={"date": date.today().isoformat(), "amount": 3000, "description": "Gas", "account_id": a["checking"]}).status_code < 300
    after = lambda: client.get("/api/state").json()["overview"]
    cards = after()["cards_owed"]
    assert client.post(f"/api/checkin/{month}", json={"checking": 100000}).status_code == 200
    assert after()["checking_after"] == 100000 - cards
    assert client.post("/api/transactions", json={"date": date.today().isoformat(), "amount": 2500, "description": "Food", "account_id": a["checking"]}).status_code < 300
    assert after()["checking_after"] == 97500 - cards
    assert client.get("/api/state").json()["settings"]["checking_now"] == 100000
