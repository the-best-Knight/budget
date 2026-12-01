def _seed(client):
    st = client.get("/api/state").json()
    acct = st["accounts"][0]["id"]
    cats = {c["name"]: c["id"] for c in st["categories"]}
    for d, amt, cat in [("2026-09-03", 1000, "Fuel"), ("2026-10-05", 2000, "Fuel"), ("2026-10-09", 500, "Dining Out"),
                        ("2026-11-01", 700, "Dining Out"), ("2026-11-02", 99999, "Not spending"), ("2026-08-30", 4000, "Fuel")]:
        client.post("/api/transactions", json={"date": d, "description": "X", "amount": amt, "account_id": acct, "category_id": cats[cat]})
    return cats


def test_month_by_month_totals(client):
    cats = _seed(client)
    r = client.get("/api/reports?month=2026-11&span=3").json()
    assert [m["month"] for m in r["months"]] == ["2026-09", "2026-10", "2026-11"]
    assert [m["spent"] for m in r["months"]] == [1000, 2500, 700]            # August is outside, Not spending never counts
    oct_ = r["months"][1]
    assert oct_["by_category"][str(cats["Fuel"])] == 2000 and oct_["by_category"][str(cats["Dining Out"])] == 500
    assert "Not spending" not in [c["name"] for c in r["categories"]]


def test_span_crosses_the_year(client):
    r = client.get("/api/reports?month=2027-02&span=6").json()
    assert [m["month"] for m in r["months"]] == ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02"]


def test_nine_months(client):
    assert len(client.get("/api/reports?month=2026-11&span=9").json()["months"]) == 9


def test_detail_for_the_last_month(client):
    st = client.get("/api/state").json()
    acct = st["accounts"][0]["id"]
    for d, desc, amt in [("2026-11-02", "Costco", 5000), ("2026-11-09", "costco ", 3000), ("2026-11-20", "Target", 7000),
                         ("2026-10-03", "Aldi", 1000), ("2026-10-25", "Aldi", 9000)]:
        client.post("/api/transactions", json={"date": d, "description": desc, "amount": amt, "account_id": acct})
    det = client.get("/api/reports?month=2026-11&span=3").json()["detail"]
    assert det["top_stores"][0] == {"name": "Costco", "total": 8000, "count": 2}     # same store, any case or spacing
    assert [b["amount"] for b in det["biggest"]] == [7000, 5000, 3000]


def test_bad_span(client):
    assert client.get("/api/reports?span=7").status_code == 422
    assert client.get("/api/reports?month=nope").status_code == 422


def test_only_your_household(client):
    client.post("/api/admin/users", json={"username": "friend", "password": "correct horse battery", "household": "Other"})
    _seed(client)
    client.post("/api/logout", json={}); client.cookies.clear()
    client.post("/api/login", json={"username": "friend", "password": "correct horse battery"})
    r = client.get("/api/reports?month=2026-11&span=3").json()
    assert all(m["spent"] == 0 for m in r["months"])


def test_spending_per_card_and_card_colors(client):
    st = client.get("/api/state").json()
    acc = {a["kind"]: a for a in st["accounts"]}
    card, chk = acc["credit"], acc["checking"]
    for d, amt, a in [("2026-11-02", 5000, card["id"]), ("2026-11-03", 2000, chk["id"]), ("2026-11-04", 1000, card["id"])]:
        client.post("/api/transactions", json={"date": d, "description": "X", "amount": amt, "account_id": a})
    r = client.get("/api/reports?month=2026-11&span=3").json()
    assert r["months"][-1]["by_account"] == {str(card["id"]): 6000, str(chk["id"]): 2000}
    body = {"name": card["name"], "kind": "credit", "csv_negative_is_spend": True}
    assert client.put(f"/api/accounts/{card['id']}", json={**body, "color": "gold"}).status_code == 200
    assert next(a for a in client.get("/api/reports?month=2026-11&span=3").json()["accounts"] if a["id"] == card["id"])["color"] == "gold"
    assert client.put(f"/api/accounts/{card['id']}", json={**body, "color": "#ff00ff"}).status_code == 422


def test_paid_from_savings_is_not_in_card_spending(client):
    st = client.get("/api/state").json()
    acc = {a["kind"]: a["id"] for a in st["accounts"]}
    client.post("/api/transactions", json={"date": "2026-11-05", "description": "Tires", "amount": 60000, "account_id": acc["emergency"]})
    client.post("/api/transactions", json={"date": "2026-11-06", "description": "Lunch", "amount": 1500, "account_id": acc["credit"]})
    m = client.get("/api/reports?month=2026-11&span=3").json()["months"][-1]
    assert m["spent"] == 1500 and m["by_account"] == {str(acc["credit"]): 1500}
