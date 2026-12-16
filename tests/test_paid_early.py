"""A paycheck that came in early (or late) can have its date changed. It still counts as the same
scheduled paycheck, so that payday isn't asked about again or counted twice."""
from datetime import date, timedelta


def _job(client, day1, day2):
    r = client.post("/api/incomes", json={"name": "Job", "amount": 150000, "schedule": "semimonthly", "day1": day1, "day2": day2})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _state(client, month):
    return client.get("/api/state", params={"month": month}).json()


def test_moving_a_logged_paycheck_keeps_it_logged(client):
    today = date.today()
    month = today.strftime("%Y-%m")
    payday = today.replace(day=min(today.day, 28))
    other = 1 if payday.day != 1 else 2
    inc = _job(client, payday.day, other)
    r = client.post("/api/payday", json={"income_id": inc, "payday": payday.isoformat(), "amount": 150000})
    assert r.status_code == 200, r.text
    log_id = r.json()["log_id"]
    early = payday - timedelta(days=2) if payday.day > 2 else payday
    if early.month != payday.month:
        early = payday
    r = client.put(f"/api/income_log/{log_id}", json={"date": early.isoformat(), "amount": 150000, "source": "Job"})
    assert r.status_code == 200, r.text

    s = _state(client, month)
    row = [x for x in s["overview"]["received"] if x["id"] == log_id][0]
    assert row["date"] == early.isoformat() and row["payday"] == payday.isoformat()
    assert any(x["payday"] == payday.isoformat() for x in s["overview"]["logged"])
    # not asked about again
    assert not any(p["income_id"] == inc and p["date"] == payday.isoformat() for p in s.get("pay_due", []))
    # logging the same payday again is refused, even though the date moved
    again = client.post("/api/payday", json={"income_id": inc, "payday": payday.isoformat(), "amount": 150000})
    assert again.status_code == 409


def test_old_rows_without_a_payday_behave_as_before(client):
    today = date.today()
    r = client.post("/api/income_log", json={"date": today.isoformat(), "amount": 5000, "source": "Side work"})
    assert r.status_code in (200, 201), r.text
    s = _state(client, today.strftime("%Y-%m"))
    row = [x for x in s["overview"]["received"] if x["source"] == "Side work"][0]
    assert row["payday"] == row["date"]          # empty payday reads as the date


def test_the_date_field_is_on_logged_pay_in_purchases():
    from pathlib import Path
    js = (Path(__file__).parent.parent / "app" / "static" / "js" / "04-purchases.js").read_text()
    assert "labeled('inc-date-' + r.id, 'Came in on', when)" in js
    assert "save('PUT', '/api/income_log/' + r.id" in js
