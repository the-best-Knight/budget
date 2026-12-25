"""Trips (TDY, PCS) that get paid back, and what a paycheck is made of."""
from datetime import date

import pytest

from app import db
from app.errors import Conflict
from app.services import spending

JSON = {"content-type": "application/json"}
TODAY = date.today().isoformat()
MONTH = TODAY[:7]


def _state(client):
    return client.get("/api/state").json()


def _ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


@pytest.fixture
def trip(client):
    accts = {a["kind"]: a["id"] for a in _state(client)["accounts"]}
    cat = _ok(client.post("/api/categories", json={"name": "Food", "monthly_limit": 100000}), 201)["id"]
    client.post(f"/api/checkin/{MONTH}", json={"checking": 300000, "savings": [], "cards": []})
    t = _ok(client.post("/api/trips", json={"kind": "tdy", "name": "Training", "start": "2026-12-01", "end": "2026-12-05"}), 201)["id"]
    buy = lambda amt, **kw: _ok(client.post("/api/transactions", json={"date": TODAY, "description": f"Hotel {amt}", "amount": amt, "account_id": kw.get("account_id", accts["credit"]), "category_id": cat}), 201)["id"]
    on = lambda tx, trip_id=t: client.post(f"/api/transactions/{tx}/trip", json={"trip_id": trip_id})
    pay = lambda amt: client.post("/api/trip_pay", json={"trip_id": t, "date": TODAY, "amount": amt, "note": "Voucher"})
    return {"id": t, "buy": buy, "on": on, "pay": pay, "cat": cat, **accts}


def _trip(client):
    return _state(client)["trips"][0]


def test_a_trip_purchase_leaves_the_budget_but_the_card_still_owes_it(client, trip):
    tx = trip["buy"](40000)
    before = _state(client)["overview"]
    _ok(trip["on"](tx))
    st = _state(client)
    assert before["spent"] - st["overview"]["spent"] == 40000
    owed = lambda o: next(c["owed"] for c in o["cards"] if c["account_id"] == trip["credit"])
    assert owed(st["overview"]) == owed(before) == 40000
    t = _trip(client)
    assert (t["cost"], t["received"], [p["id"] for p in t["purchases"]]) == (40000, 0, [tx])
    _ok(trip["on"](tx, None))                                  # off the trip: back in the budget
    assert _state(client)["overview"]["spent"] == before["spent"] and _trip(client)["cost"] == 0


def test_only_part_of_a_purchase_can_be_claimed(client, trip):
    tx = trip["buy"](10000)
    _ok(client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 6000}))
    _ok(trip["on"](tx))
    t = _trip(client)
    assert t["cost"] == 6000 and t["purchases"][0]["amount"] == 10000
    assert _state(client)["overview"]["spent"] == 4000


def test_settling_with_extra_adds_income_and_opening_takes_it_out(client, trip):
    _ok(trip["on"](trip["buy"](40000)))
    _ok(trip["pay"](20000), 201)
    _ok(trip["pay"](25000), 201)
    before = _state(client)["overview"]
    assert _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))["difference"] == 5000
    st = _state(client)
    assert [(r["source"], r["amount"]) for r in st["overview"]["received"]] == [("Training (extra)", 5000)]
    assert st["trips"][0]["settled"] == TODAY
    _ok(client.post(f"/api/trips/{trip['id']}/open", headers=JSON))
    st = _state(client)
    assert st["overview"]["received"] == before["received"] and st["trips"][0]["settled"] is None


def test_settling_short_counts_what_you_covered(client, trip):
    _ok(trip["on"](trip["buy"](40000)))
    _ok(trip["pay"](30000), 201)
    before = _state(client)
    assert _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))["difference"] == -10000
    st = _state(client)
    mine = [t for t in st["transactions"] if t["description"] == "Training (not paid back)"]
    assert [(t["amount"], t["account_id"]) for t in mine] == [(10000, trip["checking"])]
    assert st["overview"]["spent"] == before["overview"]["spent"] + 10000
    assert st["forecast"]["now"] == before["forecast"]["now"] - 10000    # the card is owed 400, only 300 came in
    _ok(client.post(f"/api/trips/{trip['id']}/open", headers=JSON))
    assert _state(client)["overview"]["spent"] == before["overview"]["spent"]


def test_even_adds_nothing(client, trip):
    _ok(trip["on"](trip["buy"](40000)))
    _ok(trip["pay"](40000), 201)
    n = len(_state(client)["transactions"])
    assert _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))["difference"] == 0
    assert len(_state(client)["transactions"]) == n and _state(client)["overview"]["received"] == []


def test_a_settled_trip_is_locked(client, trip):
    tx, other = trip["buy"](40000), trip["buy"](5000)
    _ok(trip["on"](tx))
    p = _ok(trip["pay"](40000), 201)["id"]
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    row = next(t for t in _state(client)["transactions"] if t["id"] == tx)
    body = {k: row[k] for k in ("date", "description", "amount", "account_id", "category_id")}
    assert client.post(f"/api/trips/{trip['id']}/settle", headers=JSON).status_code == 409
    assert trip["on"](other).status_code == trip["on"](tx, None).status_code == trip["pay"](1).status_code == 409
    assert client.delete(f"/api/trip_pay/{p}", headers=JSON).status_code == 409
    assert client.delete(f"/api/transactions/{tx}", headers=JSON).status_code == 409
    assert client.put(f"/api/transactions/{tx}", json={**body, "amount": 1}).status_code == 409
    assert client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 0}).status_code == 409
    assert _trip(client)["cost"] == 40000


def test_removing_trips_and_months(client, trip):
    _ok(trip["pay"](100), 201)
    _ok(client.delete(f"/api/trips/{trip['id']}", headers=JSON))     # no purchases, not settled: it can go
    assert _state(client)["trips"] == []
    assert client.delete(f"/api/trips/{trip['id']}", headers=JSON).status_code == 404
    t2 = _ok(client.post("/api/trips", json={"kind": "pcs", "name": "Move"}), 201)["id"]
    _ok(client.post("/api/trip_pay", json={"trip_id": t2, "date": TODAY, "amount": 100}), 201)
    _ok(client.post("/api/data/remove-month", json={"month": MONTH, "confirm": MONTH}))
    assert _trip(client)["received"] == 0


def test_a_trip_with_purchases_cant_be_removed(client, trip):
    first, second = trip["buy"](40000), trip["buy"](10000)
    _ok(client.post(f"/api/transactions/{second}/paid-back", json={"amount": 6000}))   # split: still one purchase
    _ok(trip["on"](first))
    _ok(trip["on"](second))
    before = _state(client)
    r = client.delete(f"/api/trips/{trip['id']}", headers=JSON)
    assert r.status_code == 409 and "still has 2 purchases" in r.json()["detail"]
    after = _state(client)
    assert after["trips"] == before["trips"] and after["transactions"] == before["transactions"]
    _ok(trip["on"](first, None))
    assert "still has a purchase" in client.delete(f"/api/trips/{trip['id']}", headers=JSON).json()["detail"]
    _ok(trip["on"](second, None))
    _ok(client.delete(f"/api/trips/{trip['id']}", headers=JSON))                       # emptied: now it can go
    st = _state(client)
    assert st["trips"] == [] and st["overview"]["spent"] == 50000                      # both count in the budget again


@pytest.mark.parametrize("paid", [45000, 30000])   # settling added income, or a purchase
def test_a_settled_trip_cant_be_removed(client, trip, paid):
    _ok(trip["on"](trip["buy"](40000)))
    _ok(trip["pay"](paid), 201)
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    before = _state(client)
    r = client.delete(f"/api/trips/{trip['id']}", headers=JSON)
    assert r.status_code == 409 and "settled" in r.json()["detail"]
    after = _state(client)
    assert after["trips"] == before["trips"] and after["transactions"] == before["transactions"]
    assert after["overview"]["received"] == before["overview"]["received"]


def test_a_settled_trip_with_no_purchases_cant_be_removed(client, trip):
    _ok(trip["pay"](5000), 201)                                 # paid for a trip that cost nothing: all income
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    assert client.delete(f"/api/trips/{trip['id']}", headers=JSON).status_code == 409
    _ok(client.post(f"/api/trips/{trip['id']}/open", headers=JSON))
    _ok(client.delete(f"/api/trips/{trip['id']}", headers=JSON))
    assert _state(client)["overview"]["received"] == []


def _no_checking(client, trip):
    acct = next(a for a in _state(client)["accounts"] if a["id"] == trip["checking"])
    body = {k: acct[k] for k in ("name", "color", "csv_negative_is_spend", "credit_limit") if k in acct}
    _ok(client.put(f"/api/accounts/{trip['checking']}", json={**body, "kind": "cash"}))


def test_settling_short_without_checking_says_so_and_changes_nothing(client, trip):
    _ok(trip["on"](trip["buy"](40000)))
    _ok(trip["pay"](30000), 201)
    _no_checking(client, trip)
    before = _state(client)["transactions"]
    r = client.post(f"/api/trips/{trip['id']}/settle", headers=JSON)
    assert r.status_code == 409 and "checking account" in r.json()["detail"]
    st = _state(client)
    assert st["trips"][0]["settled"] is None and st["transactions"] == before


def test_settling_with_extra_needs_no_checking_account(client, trip):
    _ok(trip["on"](trip["buy"](40000)))
    _ok(trip["pay"](45000), 201)
    _no_checking(client, trip)
    assert _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))["difference"] == 5000


def test_the_shortfall_goes_on_the_first_checking_account(client, trip):
    _ok(client.post("/api/accounts", json={"name": "Second checking", "kind": "checking", "csv_negative_is_spend": True, "credit_limit": 0}), 201)
    _ok(trip["on"](trip["buy"](40000)))
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    mine = [t for t in _state(client)["transactions"] if t["description"] == "Training (not paid back)"]
    assert [(t["amount"], t["account_id"]) for t in mine] == [(40000, trip["checking"])]


def _remove_month(client, month):
    return client.post("/api/data/remove-month", json={"month": month, "confirm": month})


def _settled_across_months(client, trip, paid):
    """Bought in January 2026, paid back in February, settled today."""
    tx = _ok(client.post("/api/transactions", json={"date": "2026-01-10", "description": "Hotel", "amount": 40000, "account_id": trip["credit"]}), 201)["id"]
    _ok(trip["on"](tx))
    if paid:
        _ok(client.post("/api/trip_pay", json={"trip_id": trip["id"], "date": "2026-02-10", "amount": paid}), 201)
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))


@pytest.mark.parametrize("paid", [45000, 30000])   # settling added income, or a purchase
def test_a_month_with_part_of_a_settled_trip_cant_be_removed(client, trip, paid):
    _settled_across_months(client, trip, paid)
    before = _ok(client.get("/api/export"))
    for month in ("2026-01", "2026-02", MONTH):   # its purchase, the money paid for it, what settling added
        r = _remove_month(client, month)
        assert r.status_code == 409 and "Training, a settled trip" in r.json()["detail"], month
    after = _ok(client.get("/api/export"))
    assert all(after[k] == before[k] for k in ("transactions", "trips", "trip_pay", "income_log"))
    _ok(_remove_month(client, "2026-03"))         # nothing of the trip in it
    _ok(client.post(f"/api/trips/{trip['id']}/open", headers=JSON))
    for month in ("2026-01", "2026-02", MONTH):
        _ok(_remove_month(client, month))
    assert (_trip(client)["cost"], _trip(client)["received"]) == (0, 0)


def test_a_purchase_moved_to_another_budget_month_locks_that_month(client, trip):
    tx = _ok(client.post("/api/transactions", json={"date": "2026-01-31", "description": "Hotel", "amount": 40000,
                                                    "account_id": trip["credit"], "budget_month": "2026-02"}), 201)["id"]
    _ok(client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 30000}))   # split: the parts count too
    _ok(trip["on"](tx))
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    _ok(_remove_month(client, "2026-01"))
    assert _remove_month(client, "2026-02").status_code == 409
    assert _trip(client)["cost"] == 30000


def test_another_households_settled_trip_doesnt_lock_the_month(client, trip):
    _settled_across_months(client, trip, 45000)
    c = db.connect()
    mine = c.execute("SELECT household_id FROM trips").fetchone()[0]
    with pytest.raises(Conflict):
        spending.check_month_removable(c, mine, "2026-01")
    spending.check_month_removable(c, mine + 1, "2026-01")
    c.close()


def test_bad_trips(client, trip):
    assert client.post("/api/trips", json={"kind": "tdy", "name": "X", "start": "2026-12-05", "end": "2026-12-01"}).status_code == 422
    assert client.post("/api/trips", json={"kind": "vacation", "name": "X"}).status_code == 422
    refund = _ok(client.post("/api/transactions", json={"date": TODAY, "description": "Back", "amount": -500, "account_id": trip["credit"]}), 201)["id"]
    assert trip["on"](refund).status_code == 422 and trip["on"](refund, 9999).status_code == 404


def test_pay_pieces(client):
    inc = _ok(client.post("/api/incomes", json={"name": "Military pay", "amount": 250000, "schedule": "semimonthly", "day1": 1, "day2": 15}), 201)["id"]
    before = _state(client)["overview"]["take_home"]
    _ok(client.put(f"/api/incomes/{inc}/parts", json={"parts": [["Base pay", 400000], ["BAH", 180000], ["BAS", 46000]]}))
    st = _state(client)
    assert [(p["name"], p["amount"], p["income_id"]) for p in st["pay_parts"]] == [("Base pay", 400000, inc), ("BAH", 180000, inc), ("BAS", 46000, inc)]
    assert st["overview"]["take_home"] == before                # only to look at
    _ok(client.put(f"/api/incomes/{inc}/parts", json={"parts": [["Base pay", 410000]]}))
    assert [p["amount"] for p in _state(client)["pay_parts"]] == [410000]
    assert client.put(f"/api/incomes/{inc}/parts", json={"parts": [["", 1]]}).status_code == 422
    assert client.delete(f"/api/incomes/{inc}", headers=JSON).status_code == 200
    assert _state(client)["pay_parts"] == []


def test_the_export_has_everything(client, trip):
    _ok(trip["pay"](100), 201)
    out = _ok(client.get("/api/export"))
    assert out["trips"][0]["name"] == "Training" and out["trip_pay"][0]["amount"] == 100
    assert {"incomes", "pay_parts", "goals", "goal_log", "payments", "retirement"} <= set(out)


def test_an_older_database_upgrades(tmp_path):
    path = str(tmp_path / "old.db")
    db.init(path)
    c = db.connect(path)
    c.executescript("DROP TABLE trip_pay; DROP TABLE pay_parts; ALTER TABLE transactions DROP COLUMN trip_id; DROP TABLE trips; PRAGMA user_version = 31;")
    c.close()
    db.init(path)
    c = db.connect(path)
    assert "trip_id" in [r[1] for r in c.execute("PRAGMA table_info(transactions)")]
    assert [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("trips", "trip_pay", "pay_parts")] == [0, 0, 0]
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    c.close()
