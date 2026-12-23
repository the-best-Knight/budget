import sqlite3

from app import db
from app.domain import plan


def _hourly(client, **kw):
    body = {"name": "Job", "amount": 30000, "schedule": "biweekly", "anchor": "2026-11-06", "varies": True,
            "hourly_rate": 1500, "shift_hours": 600, **kw}
    r = client.post("/api/incomes", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_estimate_is_hours_times_rate_less_taxes():
    inc = {"schedule": "biweekly", "hourly_rate": 1500, "keep_pct": 0}
    e = plan.hourly_estimate(inc, [600, 1000, 400, 800])   # 6, 10, 4 and 8 hours: 28
    assert e["hours"] == 2800 and e["gross"] == 42000 and e["net"] == round(42000 * 9235 / 10000)


def test_hours_past_40_a_week_are_time_and_a_half():
    inc = {"schedule": "weekly", "hourly_rate": 2000, "keep_pct": 10000}
    e = plan.hourly_estimate(inc, [1000] * 5)   # 50 hours, 10 over
    assert e["overtime"] == 1000 and e["gross"] == 2000 * 55 == e["net"]


def test_hours_for_a_payday_set_its_expected_amount(client):
    iid = _hourly(client)
    r = client.put("/api/paychecks", json={"income_id": iid, "payday": "2026-11-20", "shifts": [600, 1000, 400, 400]})
    assert r.status_code == 200 and r.json()["gross"] == 36000
    pays = client.get("/api/state?month=2026-11").json()["paydays"]
    p = next(x for x in pays if x["date"] == "2026-11-20")
    assert p["estimate"]["hours"] == 2400 and p["amount"] == round(36000 * 9235 / 10000)
    assert next(x for x in pays if x["date"] == "2026-11-06")["amount"] == 30000   # no hours typed: the usual check
    client.delete(f"/api/paychecks/{iid}/2026-11-20", headers={"Content-Type": "application/json"})
    assert next(x for x in client.get("/api/state?month=2026-11").json()["paydays"] if x["date"] == "2026-11-20")["estimate"] is None


def test_a_real_check_teaches_the_take_home_share(client):
    iid = _hourly(client)
    client.put("/api/paychecks", json={"income_id": iid, "payday": "2026-11-20", "shifts": [600, 1000, 400, 400]})   # $360 gross
    client.post("/api/income_log", json={"date": "2026-11-20", "amount": 32400, "source": "Job"})                # kept 90%
    inc = next(i for i in client.get("/api/state?month=2026-11").json()["incomes"] if i["id"] == iid)
    assert inc["keep_pct"] == 9000 and inc["keep"] == 9000


def test_hours_need_an_hourly_income(client):
    iid = _hourly(client, hourly_rate=0)
    assert client.put("/api/paychecks", json={"income_id": iid, "payday": "2026-11-20", "shifts": [100]}).status_code == 422


def test_v18_incomes_get_hourly_columns(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    old = db.SCHEMA.split("-- Hours worked for one hourly payday")[0]
    old = old.replace(""",
  hourly_rate INTEGER NOT NULL DEFAULT 0,  -- paid by the hour: cents an hour (0 = not hourly)
  shift_hours INTEGER NOT NULL DEFAULT 0,  -- usual hours a shift, in hundredths (750 = 7.5)
  keep_pct INTEGER NOT NULL DEFAULT 0      -- share of gross kept after taxes, in hundredths of a
                                           -- percent, learned from real checks (0 = not known yet)
);""", "\n);")
    conn.executescript(old)
    conn.execute("PRAGMA user_version = 18")
    conn.commit(); conn.close()
    conn = db.connect(path); conn.executescript(db.SCHEMA); db.migrate(conn)
    assert {"hourly_rate", "shift_hours", "keep_pct"} <= set(db._columns(conn, "incomes"))


def _fixed(client, amount=210000):
    r = client.post("/api/incomes", json={"name": "Pay", "amount": amount, "schedule": "semimonthly", "day1": 1, "day2": 15})
    return r.json()["id"]


def _usual(client, iid):
    return next(i for i in client.get("/api/state?month=2026-11").json()["incomes"] if i["id"] == iid)


def test_fixed_pay_logs_and_only_changes_usual_when_asked(client):
    iid = _fixed(client)
    r = client.post("/api/payday", json={"income_id": iid, "payday": "2026-11-01", "amount": 205000}).json()
    assert _usual(client, iid)["amount"] == 210000 and r["prev_amount"] == 210000
    client.post("/api/payday", json={"income_id": iid, "payday": "2026-11-15", "amount": 220000, "make_usual": True})
    assert _usual(client, iid)["amount"] == 220000
    received = client.get("/api/state?month=2026-11").json()["overview"]["received"]
    assert sorted(x["amount"] for x in received) == [205000, 220000]


def test_varying_pay_follows_the_last_three_checks(client):
    iid = _hourly(client, hourly_rate=0)   # varies, not hourly
    for day, amt in (("2026-10-09", 20000), ("2026-10-23", 30000), ("2026-11-06", 40000), ("2026-11-20", 50000)):
        client.post("/api/payday", json={"income_id": iid, "payday": day, "amount": amt})
    assert _usual(client, iid)["amount"] == 40000   # (30000 + 40000 + 50000) / 3


def test_undo_puts_everything_back(client):
    iid = _hourly(client)
    client.put("/api/paychecks", json={"income_id": iid, "payday": "2026-11-20", "shifts": [600, 600, 600, 600]})
    r = client.post("/api/payday", json={"income_id": iid, "payday": "2026-11-20", "amount": 32400}).json()
    inc = _usual(client, iid)
    assert inc["keep_pct"] == 9000 and inc["amount"] == 32400
    assert client.post("/api/payday/undo", json=r).status_code == 200
    inc = _usual(client, iid)
    assert inc["keep_pct"] == 0 and inc["amount"] == 30000
    assert client.get("/api/state?month=2026-11").json()["overview"]["received"] == []


def test_recent_unlogged_paydays_cross_the_month(client, monkeypatch):
    import datetime as dt
    from app import routes_budget

    class Today(dt.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 2)
    monkeypatch.setattr(routes_budget, "date", Today)
    iid = client.post("/api/incomes", json={"name": "Job", "amount": 30000, "schedule": "biweekly", "anchor": "2026-11-27"}).json()["id"]
    due = client.get("/api/state?month=2026-12").json()["pay_due"]
    assert [p["date"] for p in due] == ["2026-11-27"]   # last Friday of November, asked about in December
    client.post("/api/payday", json={"income_id": iid, "payday": "2026-11-27", "amount": 30000})
    assert client.get("/api/state?month=2026-12").json()["pay_due"] == []


def test_hours_can_be_one_total_for_the_pay_period(client):
    iid = _hourly(client)
    r = client.put("/api/paychecks", json={"income_id": iid, "payday": "2026-11-20", "shifts": [2400]})   # 24 hours, typed as a total
    assert r.status_code == 200 and r.json()["gross"] == 36000
    assert client.put("/api/paychecks", json={"income_id": iid, "payday": "2026-11-20", "shifts": [20001]}).status_code == 422


def test_the_same_paycheck_cant_be_logged_twice(client):
    iid = client.post("/api/incomes", json={"name": "Salary", "amount": 215000, "schedule": "semimonthly", "day1": 1, "day2": 15}).json()["id"]
    assert client.post("/api/payday", json={"income_id": iid, "payday": "2026-11-15", "amount": 215000}).status_code == 200
    r = client.post("/api/payday", json={"income_id": iid, "payday": "2026-11-15", "amount": 215000})   # from the other phone
    assert r.status_code == 409 and r.json()["detail"] == "Salary for Nov 15 is already logged."
