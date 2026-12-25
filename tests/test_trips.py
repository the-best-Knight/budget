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


def _settled(client, trip, paid, amount=40000):
    """A trip with one purchase, settled. Returns the purchase's id."""
    tx = trip["buy"](amount)
    _ok(trip["on"](tx))
    _ok(trip["pay"](paid), 201)
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    return tx


def _refused(client, r, says):
    """Turned down with a message that says why and to open the trip."""
    assert r.status_code == 409, r.text
    assert says in r.json()["detail"] and "Open the trip again first" in r.json()["detail"]


def _numbers(client):
    out = _ok(client.get("/api/export"))
    return {k: out[k] for k in ("transactions", "trips", "trip_pay", "income_log", "categories")}, _state(client)["trips"]


def _row(client, tx, **changes):
    row = next(t for t in _state(client)["transactions"] if t["id"] == tx)
    return {**{k: row[k] for k in ("date", "description", "amount", "account_id", "category_id")}, **changes}


def _added_purchase(client):
    return next(t["id"] for t in _state(client)["transactions"] if t["description"] == "Training (not paid back)")


def _import(client, trip, amount, **kw):
    csv = f"Date,Description,Amount\n{TODAY[5:7]}/{TODAY[8:]}/{TODAY[:4]},HOTEL {amount},-{amount / 100:.2f}\n"
    return _ok(client.post("/api/import", json={"account_id": trip["credit"], "csv": csv, "file_name": "bank.csv", **kw}))


def test_an_import_with_a_settled_trips_purchase_cant_be_undone(client, trip):
    imp = _import(client, trip, 40000)["import_id"]
    tx = _state(client)["transactions"][0]["id"]
    _ok(client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 30000}))   # split: its parts go with it
    _ok(trip["on"](tx))
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    before = _numbers(client)
    _refused(client, client.delete(f"/api/imports/{imp}", headers=JSON), "That import has purchases from Training")
    assert _numbers(client) == before
    _ok(client.post(f"/api/trips/{trip['id']}/open", headers=JSON))
    assert _ok(client.delete(f"/api/imports/{imp}", headers=JSON)) == {"removed": 2}


def test_an_import_with_nothing_on_a_settled_trip_can_be_undone(client, trip):
    _settled(client, trip, 40000)
    imp = _import(client, trip, 1234)["import_id"]
    assert _ok(client.delete(f"/api/imports/{imp}", headers=JSON)) == {"removed": 1}


def test_the_purchase_settling_added_stays_while_its_settled(client, trip):
    _settled(client, trip, 30000)
    mine = _added_purchase(client)
    other = _ok(client.post("/api/trips", json={"kind": "pcs", "name": "Move"}), 201)["id"]
    before, says = _numbers(client), "added when Training was settled"
    _refused(client, client.delete(f"/api/transactions/{mine}", headers=JSON), says)
    _refused(client, client.put(f"/api/transactions/{mine}", json=_row(client, mine, amount=1)), says)
    _refused(client, client.post(f"/api/transactions/{mine}/paid-back", json={"amount": 100}), says)
    _refused(client, trip["on"](mine, other), says)
    assert _numbers(client) == before
    _ok(client.put(f"/api/transactions/{mine}", json=_row(client, mine, category_id=trip["cat"])))          # its category is yours to pick
    _ok(client.post("/api/transactions/categorize", json={"changes": [{"id": mine, "category_id": None}]}))
    _ok(client.post(f"/api/transactions/{mine}/split", json={"parts": [{"amount": 4000, "category_id": trip["cat"]}, {"amount": 6000}]}))
    part = next(t["id"] for t in _state(client)["transactions"] if t["split_id"] == mine and t["id"] != mine)
    _refused(client, client.delete(f"/api/transactions/{part}", headers=JSON), says)                          # a part of it too
    _ok(client.post(f"/api/trips/{trip['id']}/open", headers=JSON))
    assert not [t for t in _state(client)["transactions"] if t["description"] == "Training (not paid back)"]


def test_the_income_settling_added_stays_while_its_settled(client, trip):
    _settled(client, trip, 45000)
    row = _state(client)["overview"]["received"][0]
    pay = _ok(client.post("/api/incomes", json={"name": "Pay", "amount": 100, "schedule": "semimonthly", "day1": 1, "day2": 15}), 201)["id"]
    body, says = {"date": row["date"], "source": row["source"], "amount": row["amount"]}, "That income was added when Training was settled"
    before = _numbers(client)
    _refused(client, client.delete(f"/api/income_log/{row['id']}", headers=JSON), says)
    _refused(client, client.put(f"/api/income_log/{row['id']}", json={**body, "amount": 1}), says)
    _refused(client, client.post("/api/payday/undo", json={"log_id": row["id"], "income_id": pay, "prev_amount": 100, "prev_keep": 7500}), says)
    assert _numbers(client) == before
    _ok(client.put(f"/api/income_log/{row['id']}", json={**body, "source": "Voucher"}))                       # same amount: fine
    other = _ok(client.post("/api/income_log", json={"date": TODAY, "amount": 500, "source": "Side"}), 201)["id"]
    _ok(client.delete(f"/api/income_log/{other}", headers=JSON))


def test_a_settled_trips_purchase_keeps_its_category_in_bulk_changes(client, trip):
    tx, other = _settled(client, trip, 40000), trip["buy"](700)
    before = _numbers(client)
    changes = [{"id": other, "category_id": None}, {"id": tx, "category_id": trip["cat"]}]
    _refused(client, client.post("/api/transactions/categorize", json={"changes": changes}), "Some of those purchases are on Training")
    assert _numbers(client) == before                                                                         # none of them changed
    _ok(client.post("/api/transactions/categorize", json={"changes": changes[:1]}))


def test_the_banks_amount_cant_change_a_settled_trip(client, trip):
    tx = _ok(client.post("/api/transactions", json={"date": TODAY, "description": "HOTEL", "amount": 40000, "account_id": trip["credit"]}), 201)["id"]
    _ok(trip["on"](tx))
    _ok(client.post(f"/api/trips/{trip['id']}/settle", headers=JSON))
    csv = f"Date,Description,Amount\n{TODAY[5:7]}/{TODAY[8:]}/{TODAY[:4]},HOTEL,-401.00\n"
    send = lambda **kw: client.post("/api/import", json={"account_id": trip["credit"], "csv": csv, "add": [], **kw})
    before = _numbers(client)
    _refused(client, send(fix=[0]), "The bank\u2019s amount would change a purchase from Training")
    assert _numbers(client) == before
    assert _ok(send(keep=[0]))["updated"] == 0 and _trip(client)["cost"] == 40000                             # Keep mine still works


def test_the_banks_amount_cant_change_what_settling_added(client, trip):
    _settled(client, trip, 30000)
    csv = f"Date,Description,Amount\n{TODAY[5:7]}/{TODAY[8:]}/{TODAY[:4]},Training (not paid back),-101.00\n"
    before = _numbers(client)
    r = client.post("/api/import", json={"account_id": trip["checking"], "csv": csv, "add": [], "fix": [0]})
    _refused(client, r, "added when Training was settled")
    assert _numbers(client) == before


def test_paid_back_stays_while_a_settled_trip_uses_it(client, trip):
    _settled(client, trip, 40000)
    pb = next(c for c in _state(client)["categories"] if c["name"] == "Paid back")
    body, says = {"name": "Paid back", "monthly_limit": 0, "counts": False}, "That category has purchases from Training"
    before = _numbers(client)
    _refused(client, client.delete(f"/api/categories/{pb['id']}", headers=JSON), says)
    _refused(client, client.put(f"/api/categories/{pb['id']}", json={**body, "name": "Work"}), says)
    _refused(client, client.put(f"/api/categories/{pb['id']}", json={**body, "counts": True}), says)
    assert _numbers(client) == before and _trip(client)["cost"] == 40000
    _ok(client.put(f"/api/categories/{pb['id']}", json={**body, "monthly_limit": 100}))
    _ok(client.put(f"/api/categories/{trip['cat']}", json={"name": "Meals", "monthly_limit": 5}))             # other categories don't matter
    _ok(client.delete(f"/api/categories/{trip['cat']}", headers=JSON))


def test_money_paid_for_a_settled_trip_cant_move_to_another(client, trip):
    _settled(client, trip, 40000)
    pay, other = _trip(client)["pays"][0], _ok(client.post("/api/trips", json={"kind": "pcs", "name": "Move"}), 201)["id"]
    r = client.put(f"/api/trip_pay/{pay['id']}", json={"trip_id": other, "date": TODAY, "amount": pay["amount"]})
    assert r.status_code == 409 and next(t for t in _state(client)["trips"] if t["id"] == trip["id"])["received"] == 40000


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
