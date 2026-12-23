import sqlite3

from app import db
from app.domain import plan


def test_logged_income_counts_in_take_home(client):
    client.put("/api/months/2026-11", json={"paycheck1": 100000, "paycheck2": None, "checking_start": None})
    assert client.post("/api/income_log", json={"date": "2026-11-12", "amount": 45000, "source": "Deck job"}).status_code == 201
    client.post("/api/income_log", json={"date": "2026-10-30", "amount": 9999, "source": "Other month"})
    o = client.get("/api/state?month=2026-11").json()["overview"]
    assert o["take_home"] == 145000 and o["income_logged"] == 45000
    assert [r["source"] for r in o["received"]] == ["Deck job"]
    assert o["left_over"] is not None            # works without two paychecks once income is logged


def test_income_log_rejects_bad_input(client):
    assert client.post("/api/income_log", json={"date": "2026-11-12", "amount": 0}).status_code == 422
    assert client.post("/api/income_log", json={"date": "someday", "amount": 5}).status_code == 422


def test_irregular_pay_has_no_paydays(client):
    assert client.post("/api/incomes", json={"name": "Jobs", "amount": 250000, "schedule": "irregular"}).status_code == 201
    assert plan.paydays({"schedule": "irregular"}, "2026-11") == []
    assert client.get("/api/state").json()["paydays"] == []


def test_v12_incomes_table_accepts_irregular_after_upgrade(tmp_path):
    path = str(tmp_path / "v12.db")
    conn = db.init(path)
    hh = db.create_household(conn, "Home")
    conn.execute("INSERT INTO incomes (household_id, name, amount, schedule) VALUES (?, 'Pay', 100, 'monthly')", (hh,))
    conn.commit(); conn.close()
    old = sqlite3.connect(path)
    old.executescript("""
        PRAGMA foreign_keys = OFF;
        CREATE TABLE i2 (id INTEGER PRIMARY KEY, household_id INTEGER NOT NULL REFERENCES households(id), name TEXT NOT NULL,
          amount INTEGER NOT NULL, schedule TEXT NOT NULL CHECK (schedule IN ('monthly', 'semimonthly', 'biweekly', 'weekly')),
          day1 INTEGER NOT NULL DEFAULT 1, day2 INTEGER, anchor TEXT, position INTEGER NOT NULL DEFAULT 0);
        INSERT INTO i2 SELECT id, household_id, name, amount, schedule, day1, day2, anchor, position FROM incomes;
        DROP TABLE incomes; ALTER TABLE i2 RENAME TO incomes; PRAGMA user_version = 12;""")
    old.close()
    conn = db.init(path)
    assert conn.execute("SELECT name FROM incomes").fetchone()[0] == "Pay"
    conn.execute("INSERT INTO incomes (household_id, name, amount, schedule) VALUES (?, 'Jobs', 1, 'irregular')", (hh,))
