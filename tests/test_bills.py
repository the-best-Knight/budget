import sqlite3
from datetime import date

from app import db

THIS = date.today().strftime("%Y-%m")


def _setup(client, due_day):
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    return client.post("/api/bills", json={"name": "Phone", "amount": 5000, "due_day": due_day, "account_id": acct}).json()["id"]


def _bill(client, bid):
    st = client.get(f"/api/state?month={THIS}").json()
    return next(b for b in st["overview"]["bills"] if b["id"] == bid), st["overview"]["bills_paid"]


def test_mark_paid_before_the_due_date(client):
    bid = _setup(client, 31)                      # not due yet (or due today on the 31st)
    client.put(f"/api/bills/{bid}/paid", json={"month": THIS, "paid": True})
    b, paid_total = _bill(client, bid)
    assert b["paid"] and b["marked"] and paid_total == 5000


def test_mark_unpaid_after_the_due_date_then_back_to_auto(client):
    bid = _setup(client, 1)                       # due on the 1st, so auto-paid
    assert _bill(client, bid)[0]["paid"]
    client.put(f"/api/bills/{bid}/paid", json={"month": THIS, "paid": False})
    b, paid_total = _bill(client, bid)
    assert not b["paid"] and b["marked"] and paid_total == 0
    client.put(f"/api/bills/{bid}/paid", json={"month": THIS, "paid": None})
    b, _ = _bill(client, bid)
    assert b["paid"] and not b["marked"]


def test_marks_belong_to_one_month(client):
    bid = _setup(client, 31)
    client.put(f"/api/bills/{bid}/paid", json={"month": "2026-01", "paid": True})
    assert not _bill(client, bid)[0]["marked"] or THIS == "2026-01"


def test_cant_mark_another_households_bill(client):
    client.post("/api/admin/users", json={"username": "friend", "password": "correct horse battery", "household": "Other"})
    conn = db.connect()
    hh = conn.execute("SELECT id FROM households WHERE name = 'Other'").fetchone()[0]
    acct = conn.execute("SELECT id FROM accounts WHERE household_id = ?", (hh,)).fetchone()[0]
    bid = conn.execute("INSERT INTO bills (household_id, name, amount, due_day, account_id) VALUES (?,?,?,?,?)",
                       (hh, "Theirs", 1, 1, acct)).lastrowid
    conn.commit(); conn.close()
    assert client.put(f"/api/bills/{bid}/paid", json={"month": THIS, "paid": True}).status_code == 404


def test_bills_can_be_reordered(client):
    a, b = _setup(client, 20), _setup(client, 5)
    assert [x["id"] for x in client.get("/api/state").json()["bills"]] == [a, b]   # in the order added
    client.put("/api/order/bills", json={"ids": [b, a]})
    assert [x["id"] for x in client.get("/api/state").json()["bills"]] == [b, a]


def test_old_bills_keep_due_day_order(tmp_path):
    path = str(tmp_path / "v3.db")
    conn = db.init(path)
    hh = db.create_household(conn, "Home")
    acct = conn.execute("SELECT id FROM accounts").fetchone()[0]
    for name, day in [("Late", 25), ("Early", 3), ("Mid", 14)]:
        conn.execute("INSERT INTO bills (household_id, name, amount, due_day, account_id) VALUES (?,?,?,?,?)", (hh, name, 1, day, acct))
    conn.commit(); conn.close()
    old = sqlite3.connect(path)    # make it look like a v3 database: no position column on bills
    old.executescript("ALTER TABLE bills DROP COLUMN position; DROP TABLE bill_marks; PRAGMA user_version = 3;")
    old.close()
    conn = db.init(path)
    assert [r[0] for r in conn.execute("SELECT name FROM bills ORDER BY position")] == ["Early", "Mid", "Late"]
