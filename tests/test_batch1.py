def _ids(client):
    st = client.get("/api/state").json()
    return {a["kind"]: a["id"] for a in st["accounts"]}, {c["name"]: c for c in st["categories"]}


def _buy(client, acct, amount, d, cat=None, bm=None, desc="X"):
    body = {"date": d, "description": desc, "amount": amount, "account_id": acct, "category_id": cat, "budget_month": bm}
    r = client.post("/api/transactions", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _month(client, m):
    return client.get(f"/api/state?month={m}").json()


# ---------- count it in next month ----------
def test_a_purchase_can_count_in_next_month(client):
    a, c = _ids(client)
    _buy(client, a["credit"], 9000, "2026-11-28", c["Dining Out"]["id"], bm="2026-12")
    nov, dec = _month(client, "2026-11"), _month(client, "2026-12")
    assert nov["overview"]["spent"] == 0 and nov["transactions"] == []
    assert dec["overview"]["spent"] == 9000
    assert dec["transactions"][0]["date"] == "2026-11-28"          # keeps its real date
    rep = client.get("/api/reports?month=2026-12&span=3").json()["months"]
    assert [m["spent"] for m in rep] == [0, 0, 9000]


def test_bad_budget_month(client):
    a, _ = _ids(client)
    r = client.post("/api/transactions", json={"date": "2026-11-28", "description": "X", "amount": 1, "account_id": a["credit"], "budget_month": "Dec"})
    assert r.status_code == 422


# ---------- card balances ----------
def test_card_balance_carries_until_paid(client):
    a, c = _ids(client)
    card = a["credit"]
    _buy(client, card, 30000, "2026-10-05", c["Groceries & Food"]["id"])
    client.post("/api/payments", json={"account_id": card, "date": "2026-10-28", "amount": 20000})
    _buy(client, card, 5000, "2026-11-03", c["Groceries & Food"]["id"])
    nov = next(x for x in _month(client, "2026-11")["overview"]["cards"] if x["account_id"] == card)
    assert nov["carried"] == 10000 and nov["charges"] == 5000 and nov["owed"] == 15000
    client.post("/api/payments", json={"account_id": card, "date": "2026-11-20", "amount": 15000, "note": "paid off"})
    nov = next(x for x in _month(client, "2026-11")["overview"]["cards"] if x["account_id"] == card)
    assert nov["paid"] == 15000 and nov["owed"] == 0 and nov["payments"][0]["note"] == "paid off"


def test_payment_needs_your_own_card(client):
    assert client.post("/api/payments", json={"account_id": 99999, "date": "2026-11-20", "amount": 1}).status_code == 404


# ---------- rollover ----------
def test_rollover_carries_leftover_and_overspending(client):
    a, c = _ids(client)
    dining = c["Dining Out"]
    body = {k: dining[k] for k in ("name", "counts")}
    client.put(f"/api/categories/{dining['id']}", json={**body, "monthly_limit": 10000, "rollover": True})
    _buy(client, a["credit"], 6000, "2026-09-10", dining["id"])      # 40 left over
    _buy(client, a["credit"], 13000, "2026-10-10", dining["id"])     # 30 over, so 10 carries
    nov = _month(client, "2026-11")
    assert nov["overview"]["rollover"][str(dining["id"])] == 1000
    assert nov["categories"][[x["id"] for x in nov["categories"]].index(dining["id"])]["monthly_limit"] == 10000   # stored limit unchanged
    groc = c["Groceries & Food"]                                     # rollover off: nothing carries
    assert str(groc["id"]) not in nov["overview"]["rollover"]
