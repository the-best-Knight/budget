"""Bills found in purchases: the suggestions, saying yes, saying no."""
from datetime import date, timedelta

from app import db


def _monthly(client, name="NETFLIX.COM", amount=1599, count=3, **more):
    """`count` charges about a month apart, the last one today."""
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    ids = [client.post("/api/transactions", json={"account_id": acct, "date": (date.today() - timedelta(days=30 * n)).isoformat(),
                                                  "description": name, "amount": amount, "duplicate_ok": True, **more}).json()["id"]
           for n in reversed(range(count))]
    return ids


def _state(client):
    return client.get("/api/state").json()


def test_a_repeating_charge_is_suggested_and_looking_saves_nothing(client):
    assert _state(client)["found"] == []
    _monthly(client)
    [f] = _state(client)["found"]
    assert f["name"] == "NETFLIX.COM" and f["amount"] == 1599 and f["every"] == "month" and "ids" not in f
    assert _state(client)["bills"] == [] and _state(client)["subscriptions"] == []


def test_as_a_subscription_no_purchase_is_repeated(client):
    _monthly(client)
    [f] = _state(client)["found"]
    r = client.post("/api/found-bills/add", json={"key": f["key"], "kind": "subscription"})
    assert r.status_code == 201 and r.json()["moved"] == 0
    s = _state(client)
    [sub] = s["subscriptions"]
    assert sub["amount"] == 1599 and sub["start_date"] == f["next_date"] > date.today().isoformat() and s["found"] == []
    before = len(s["transactions"])
    assert client.post(f"/api/months/{s['month']}/subscription-charges", json={}).json()["added"] == 0
    assert len(_state(client)["transactions"]) == before


def test_as_a_bill_this_months_money_counts_once(client):
    _monthly(client)
    [f] = _state(client)["found"]
    spent = _state(client)["overview"]["spent"]
    r = client.post("/api/found-bills/add", json={"key": f["key"], "kind": "bill"}).json()
    s = _state(client)
    this_month = [t for t in s["transactions"] if t["description"] == "NETFLIX.COM"]
    assert r["moved"] == len(this_month) >= 1
    names = {c["id"]: c["name"] for c in s["categories"]}
    assert {names[t["category_id"]] for t in this_month} == {"Not spending"}
    assert s["overview"]["spent"] == spent - 1599 * len(this_month) and s["overview"]["bills_total"] == 1599
    assert s["bills"][0]["due_day"] == f["due_day"] and s["found"] == []


def test_a_no_stays_a_no_until_undone(client):
    _monthly(client)
    [f] = _state(client)["found"]
    assert client.post("/api/found-bills/dismiss", json={"key": f["key"]}).status_code == 200
    assert client.post("/api/found-bills/dismiss", json={"key": f["key"]}).status_code == 200   # twice is fine
    assert _state(client)["found"] == []
    client.post("/api/found-bills/restore", json={"key": f["key"]})
    assert len(_state(client)["found"]) == 1


def test_a_stale_or_made_up_suggestion_adds_nothing(client):
    r = client.post("/api/found-bills/add", json={"key": "nobody|month", "kind": "bill"})
    assert r.status_code == 404 and _state(client)["bills"] == []
    _monthly(client)
    key = _state(client)["found"][0]["key"]
    assert client.post("/api/found-bills/add", json={"key": key, "kind": "loan"}).status_code == 422


def test_not_spending_is_left_out_picked_by_hand_or_by_a_rule(client):
    cats = {c["name"]: c["id"] for c in _state(client)["categories"]}
    _monthly(client, "CARD PAYMENT", 20000, category_id=cats["Not spending"])
    _monthly(client, "BROKERAGE ACH", 30000)
    assert [f["name"] for f in _state(client)["found"]] == ["BROKERAGE ACH"]
    client.post("/api/rules", json={"pattern": "brokerage", "category_id": cats["Not spending"]})
    assert _state(client)["found"] == []


def test_a_split_purchase_is_one_charge(client):
    ids = _monthly(client, "Phone Co", 9000)
    for i in ids:
        r = client.post(f"/api/transactions/{i}/split", json={"parts": [{"amount": 4000, "category_id": None}, {"amount": 5000, "category_id": None}]})
        assert r.status_code == 200, r.text
    [f] = _state(client)["found"]
    assert f["amount"] == 9000 and f["count"] == 3


def test_another_household_never_sees_or_touches_it(client):
    _monthly(client)
    key = _state(client)["found"][0]["key"]
    conn = db.connect()
    with conn:
        other = conn.execute("INSERT INTO households (name) VALUES ('Other')").lastrowid
        conn.execute("INSERT INTO found_dismissed (household_id, key) VALUES (?, ?)", (other, key))
    from app.services import subscriptions
    assert subscriptions.found(conn, other, date.today()) == []
    conn.close()
    assert len(_state(client)["found"]) == 1   # their no isn't ours


def test_a_no_goes_with_the_household(client):
    _monthly(client)
    client.post("/api/found-bills/dismiss", json={"key": _state(client)["found"][0]["key"]})
    from app import routes_data
    conn = db.connect()
    routes_data.remove_household(conn, 1)
    assert conn.execute("SELECT COUNT(*) FROM found_dismissed").fetchone()[0] == 0
    conn.close()
