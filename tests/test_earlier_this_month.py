"""Coming up's Earlier this month lists the month so far: bills paid, pay received and
subscriptions already charged."""
from datetime import date
from pathlib import Path

STATIC = Path(__file__).parent.parent / "app" / "static"
JS = (STATIC / "js" / "03-overview.js").read_text()
CALENDAR = (STATIC / "js" / "06c-bill-calendar.js").read_text()
CSS = (STATIC / "app.css").read_text()


def test_group_is_renamed_and_shows_everything():
    assert "['Earlier this month', paid]]" in JS
    assert "Paid this month" not in JS
    assert "(t.received || []).forEach(function (r) { if (r.date <= S.today) paid.push(" in JS
    assert "(x.charged || []).forEach(" in JS
    assert "past ? g[1] : g[1].slice(0, 8)" in JS   # not cut at 8


def test_beside_other_cards_it_stops_at_five_and_the_calendar_has_the_rest():
    wide = CSS[CSS.index("#view-overview{max-width:none;columns:2"):]
    wide = wide[:wide.index("\n}\n")]
    assert ".feed-past>li:nth-child(n+6){display:none}" in wide and ".feed-more{display:block}" in wide
    assert CSS.count(".feed-past>li") == 1   # phones keep the whole list
    assert "if (past && g[1].length > 5)" in JS and "onclick: showCalendar" in JS
    # the calendar holds all four kinds: paydays, other money in, bills and subscriptions
    for kind in ("S.paydays.forEach(", "(t.received || []).forEach(", "S.bills.forEach(", "S.subscriptions.forEach("):
        assert kind in CALENDAR


def test_subscription_charges_earlier_this_month(client):
    today = date.today()
    acct = client.post("/api/accounts", json={"name": "Card", "kind": "credit"})
    assert acct.status_code in (200, 201), acct.text
    start = today.replace(day=1)
    r = client.post("/api/subscriptions", json={"name": "Music", "amount": 1099, "every": "week",
                                               "start_date": start.isoformat(), "account_id": acct.json()["id"]})
    assert r.status_code in (200, 201), r.text
    s = client.get("/api/state").json()
    music = [x for x in s["subscriptions"] if x["name"] == "Music"][0]
    assert all(d < today.isoformat() and d[:7] == today.strftime("%Y-%m") for d in music["charged"])
    if today.day > 1:
        assert start.isoformat() in music["charged"]


def test_pay_received_is_in_the_state(client):
    today = date.today()
    client.post("/api/income_log", json={"date": today.replace(day=1).isoformat(), "amount": 5000, "source": "Side"})
    s = client.get("/api/state").json()
    assert any(r["source"] == "Side" for r in s["overview"]["received"])
