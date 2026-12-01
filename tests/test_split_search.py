import sqlite3

from app import db


def _cats(client):
    return {c["name"]: c["id"] for c in client.get("/api/state").json()["categories"]}


def _acct(client, kind="credit"):
    return next(a["id"] for a in client.get("/api/state").json()["accounts"] if a["kind"] == kind)


def _add(client, desc, amount, date="2026-11-10", cat=None):
    r = client.post("/api/transactions", json={"date": date, "description": desc, "amount": amount,
                                                "account_id": _acct(client), "category_id": cat})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _spent(client, name, month="2026-11"):
    st = client.get(f"/api/state?month={month}").json()
    cid = next(c["id"] for c in st["categories"] if c["name"] == name)
    return next(c["spent"] for c in st["overview"]["by_category"] if c["id"] == cid)


def test_split_counts_each_part_in_its_category_and_can_be_undone(client):
    cats = _cats(client)
    tx = _add(client, "Walmart", 6000, cat=cats["Groceries & Food"])
    r = client.post(f"/api/transactions/{tx}/split", json={"parts": [
        {"amount": 4000, "category_id": cats["Groceries & Food"]}, {"amount": 2000, "category_id": cats["Shopping & Household"]}]})
    assert r.status_code == 200, r.text
    assert _spent(client, "Groceries & Food") == 4000 and _spent(client, "Shopping & Household") == 2000
    txs = [t for t in client.get("/api/state?month=2026-11").json()["transactions"] if t["description"] == "Walmart"]
    assert len(txs) == 2 and {t["split_id"] for t in txs} == {tx}
    # changing the split from the other part works the same way
    other = next(t["id"] for t in txs if t["id"] != tx)
    assert client.post(f"/api/transactions/{other}/split", json={"parts": [{"amount": 6000, "category_id": cats["Fuel"]}]}).status_code == 200
    txs = [t for t in client.get("/api/state?month=2026-11").json()["transactions"] if t["description"] == "Walmart"]
    assert len(txs) == 1 and txs[0]["split_id"] is None and _spent(client, "Fuel") == 6000


def test_split_parts_must_add_up(client):
    cats = _cats(client)
    tx = _add(client, "Target", 5000)
    r = client.post(f"/api/transactions/{tx}/split", json={"parts": [{"amount": 3000, "category_id": cats["Fuel"]}, {"amount": 1000}]})
    assert r.status_code == 422
    r = client.post(f"/api/transactions/{tx}/split", json={"parts": [{"amount": 5000}, {"amount": 0}]})
    assert r.status_code == 422


def test_split_of_a_savings_purchase_keeps_the_balance(client):
    sav = _acct(client, "emergency")
    a = next(a for a in client.get("/api/state").json()["accounts"] if a["id"] == sav)
    client.put(f"/api/accounts/{sav}", json={"name": a["name"], "kind": "emergency", "csv_negative_is_spend": True, "balance": 100000})
    tx = client.post("/api/transactions", json={"date": "2026-11-10", "description": "Tires", "amount": 40000, "account_id": sav}).json()["id"]
    client.post(f"/api/transactions/{tx}/split", json={"parts": [{"amount": 30000}, {"amount": 10000}]})
    bal = next(a["balance"] for a in client.get("/api/state").json()["accounts"] if a["id"] == sav)
    assert bal == 60000


def test_search_finds_every_month_by_store_category_or_amount(client):
    cats = _cats(client)
    _add(client, "Kroger", 1234, date="2026-09-03")
    _add(client, "Kroger", 2000, date="2026-11-03")
    _add(client, "Shell", 4500, date="2026-10-01")
    tx = _add(client, "Costco", 9000, date="2026-08-01")
    client.post(f"/api/transactions/{tx}/split", json={"parts": [{"amount": 6000, "category_id": cats["Groceries & Food"]},
                                                                 {"amount": 3000, "category_id": cats["Pets"]}]})
    res = client.get("/api/search?q=kroger").json()["results"]
    assert [r["date"] for r in res] == ["2026-11-03", "2026-09-03"]
    assert {r["description"] for r in client.get("/api/search?q=12.34").json()["results"]} == {"Kroger"}
    pets = client.get("/api/search?q=pets").json()["results"]
    assert len(pets) == 2 and {r["description"] for r in pets} == {"Costco"}   # the whole split comes along
    assert client.get("/api/search?q=k").json()["results"] == []


def test_v16_transactions_get_a_split_column(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(db.SCHEMA.replace(",\n  split_id INTEGER", ""))
    conn.execute("PRAGMA user_version = 16")
    conn.commit(); conn.close()
    conn = db.connect(path); db.migrate(conn)
    assert "split_id" in db._columns(conn, "transactions")


def test_credit_cards_keep_a_limit(client):
    card = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "credit")
    body = {"name": card["name"], "kind": "credit", "csv_negative_is_spend": True, "credit_limit": 500000}
    assert client.put(f"/api/accounts/{card['id']}", json=body).status_code == 200
    card = next(a for a in client.get("/api/state").json()["accounts"] if a["id"] == card["id"])
    assert card["credit_limit"] == 500000
    assert client.put(f"/api/accounts/{card['id']}", json={**body, "credit_limit": -1}).status_code == 422


def test_v17_accounts_get_a_credit_limit(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(db.SCHEMA.replace(",\n  credit_limit INTEGER NOT NULL DEFAULT 0  -- credit cards: the limit, 0 if not given", ""))
    conn.execute("PRAGMA user_version = 17")
    conn.commit(); conn.close()
    conn = db.connect(path); db.migrate(conn)
    assert "credit_limit" in db._columns(conn, "accounts")
