import sqlite3

from app import db


def _accts(client):
    return {a["kind"]: a["id"] for a in client.get("/api/state").json()["accounts"]}


def _settings(client):
    st = client.get("/api/state?month=2026-11").json()
    bal = {a["kind"]: a["balance"] for a in st["accounts"] if a["kind"] in ("emergency", "hysa")}
    st["settings"]["emergency"], st["settings"]["savings"] = bal["emergency"], bal["hysa"]   # read balances where they live now
    return st


def _set_balances(client, emergency, savings):
    for a in client.get("/api/state").json()["accounts"]:
        if a["kind"] in ("emergency", "hysa"):
            body = {"name": a["name"], "kind": a["kind"], "csv_negative_is_spend": True, "balance": emergency if a["kind"] == "emergency" else savings}
            assert client.put(f"/api/accounts/{a['id']}", json=body).status_code == 200


def _buy(client, account_id, amount, desc="Tires"):
    r = client.post("/api/transactions", json={"date": "2026-11-10", "description": desc, "amount": amount, "account_id": account_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_every_household_has_both_savings_accounts(client):
    a = _accts(client)
    assert "emergency" in a and "hysa" in a


def test_paying_from_savings_skips_the_budget_and_lowers_the_balance(client):
    _set_balances(client, 100000, 500000)
    a = _accts(client)
    _buy(client, a["emergency"], 60000)
    _buy(client, a["credit"], 2500, "Lunch")
    st = _settings(client)
    assert st["settings"]["emergency"] == 40000 and st["settings"]["savings"] == 500000
    assert st["overview"]["spent"] == 2500                    # tires don't count against November
    assert st["overview"]["from_savings"] == 60000 and st["overview"]["from_savings_by"]["emergency"] == 60000
    _buy(client, a["hysa"], 10000, "Vacation deposit")
    assert _settings(client)["settings"]["savings"] == 490000


def test_editing_or_removing_puts_money_back(client):
    _set_balances(client, 100000, 0)
    a = _accts(client)
    tid = _buy(client, a["emergency"], 60000)
    body = {"date": "2026-11-10", "description": "Tires", "amount": 45000, "account_id": a["emergency"]}
    client.put(f"/api/transactions/{tid}", json=body)
    assert _settings(client)["settings"]["emergency"] == 55000      # 100000 - 45000
    client.put(f"/api/transactions/{tid}", json={**body, "account_id": a["credit"]})
    st = _settings(client)
    assert st["settings"]["emergency"] == 100000 and st["overview"]["spent"] == 45000   # now it's a normal purchase
    client.put(f"/api/transactions/{tid}", json={**body, "account_id": a["emergency"]})
    client.request("DELETE", f"/api/transactions/{tid}", json={})
    assert _settings(client)["settings"]["emergency"] == 100000


def test_balance_never_goes_below_zero(client):
    _set_balances(client, 1000, 0)
    _buy(client, _accts(client)["emergency"], 5000)
    assert _settings(client)["settings"]["emergency"] == 0


def test_v7_database_gets_wider_accounts_with_ids_kept(tmp_path):
    path = str(tmp_path / "v7.db")
    conn = db.init(path)
    hh = db.create_household(conn, "Home")
    conn.execute("DELETE FROM accounts WHERE kind IN ('emergency', 'hysa')")
    card = conn.execute("INSERT INTO accounts (household_id, name, kind) VALUES (?, 'Card', 'credit')", (hh,)).lastrowid
    conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount) VALUES (?,?,?,?,?)",
                 (hh, card, "2026-11-01", "X", 100))
    conn.commit(); conn.close()
    old = sqlite3.connect(path)   # put back the v7 shape: the narrow CHECK rule
    old.executescript("""
        PRAGMA foreign_keys = OFF;
        CREATE TABLE a2 (id INTEGER PRIMARY KEY, household_id INTEGER NOT NULL REFERENCES households(id), name TEXT NOT NULL,
          kind TEXT NOT NULL CHECK (kind IN ('credit', 'checking', 'cash')), csv_negative_is_spend INTEGER NOT NULL DEFAULT 1,
          position INTEGER NOT NULL DEFAULT 0);
        INSERT INTO a2 SELECT id, household_id, name, kind, csv_negative_is_spend, position FROM accounts; DROP TABLE accounts; ALTER TABLE a2 RENAME TO accounts;
        PRAGMA user_version = 7;""")
    old.close()
    conn = db.init(path)
    kinds = sorted(r[0] for r in conn.execute("SELECT kind FROM accounts"))
    assert kinds == ["checking", "credit", "emergency", "hysa"]   # the v8 step adds both savings kinds to old households
    assert conn.execute("SELECT account_id FROM transactions").fetchone()[0] == card    # purchases still point at the card
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert "color" in db._columns(conn, "accounts")                                      # later columns survive the rebuild
    conn.execute("INSERT INTO accounts (household_id, name, kind) VALUES (?, 'E2', 'emergency')", (hh,))   # the new rule works


def test_a_split_card_payment_takes_part_from_savings(client):
    a = _accts(client)
    _set_balances(client, 100000, 0)
    _buy(client, a["credit"], 150000)
    r1 = client.post("/api/payments", json={"account_id": a["credit"], "date": "2026-11-20", "amount": 100000})
    r2 = client.post("/api/payments", json={"account_id": a["credit"], "date": "2026-11-20", "amount": 50000, "from_id": a["emergency"]})
    assert r1.status_code == r2.status_code == 201
    st = _settings(client)
    assert st["settings"]["emergency"] == 50000
    card = next(c for c in st["overview"]["cards"] if c["account_id"] == a["credit"])
    assert card["owed"] == 0 and {p["from_id"] for p in card["payments"]} == {None, a["emergency"]}
    assert client.delete(f"/api/payments/{r2.json()['id']}", headers={"Content-Type": "application/json"}).status_code == 200
    assert _settings(client)["settings"]["emergency"] == 100000   # undo puts it back


def test_a_card_cant_be_paid_from_a_card(client):
    a = _accts(client)
    r = client.post("/api/payments", json={"account_id": a["credit"], "date": "2026-11-20", "amount": 100, "from_id": a["credit"]})
    assert r.status_code == 422


def test_v15_payments_get_a_source_column(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(db.SCHEMA.replace("from_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL", "x INTEGER"))
    conn.execute("PRAGMA user_version = 15")
    conn.commit(); conn.close()
    conn = db.connect(path); db.migrate(conn)
    assert "from_id" in db._columns(conn, "payments")


def test_moving_money_to_savings_leaves_checking_and_can_come_back(client, monkeypatch):
    from test_start_midmonth import _on
    _on(monkeypatch, 4)
    a = _accts(client)
    _set_balances(client, 100000, 0)
    client.put("/api/plan-prefs", json={"checking_now": 240000, "debt_extra": 0})
    _on(monkeypatch, 6)
    could = client.get("/api/state?month=2026-12").json()["overview"]["savings_now"]
    r = client.post("/api/payments", json={"account_id": a["emergency"], "date": "2026-12-05", "amount": 50000})
    assert r.status_code == 201, r.text
    st = client.get("/api/state?month=2026-12").json()
    assert st["forecast"]["now"] == 190000
    assert st["overview"]["savings_now"] == max(0, could - 50000)   # "you could move" counts what's moved already
    assert next(x["balance"] for x in st["accounts"] if x["id"] == a["emergency"]) == 150000
    back = client.post("/api/payments", json={"account_id": a["checking"], "date": "2026-12-05", "amount": 20000, "from_id": a["emergency"]})
    assert back.status_code == 201, back.text
    st = client.get("/api/state?month=2026-12").json()
    assert st["forecast"]["now"] == 210000
    assert next(x["balance"] for x in st["accounts"] if x["id"] == a["emergency"]) == 130000
    client.delete(f"/api/payments/{r.json()['id']}", headers={"Content-Type": "application/json"})   # undo
    st = client.get("/api/state?month=2026-12").json()
    assert st["forecast"]["now"] == 260000
    assert next(x["balance"] for x in st["accounts"] if x["id"] == a["emergency"]) == 80000


def test_a_move_needs_checking_on_one_side(client):
    a = _accts(client)
    for body in ({"account_id": a["emergency"], "from_id": a["hysa"], "amount": 100},      # savings to savings
                 {"account_id": a["checking"], "amount": 100},                            # checking to checking
                 {"account_id": a["emergency"], "amount": -100}):                         # a starting balance is for cards
        assert client.post("/api/payments", json={**body, "date": "2026-11-20"}).status_code == 422
