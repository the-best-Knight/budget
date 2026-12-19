"""A savings balance follows the money exactly: it can go below zero, and every undo puts back what was taken."""
from test_savings_pay import _accts, _buy, _set_balances


def _balance(client, kind="emergency"):
    return next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == kind)["balance"]


def test_an_overdrawn_account_shows_how_far_under(client):
    _set_balances(client, 10000, 0)
    _buy(client, _accts(client)["emergency"], 15000)
    assert _balance(client) == -5000


def test_undoing_an_overspend_puts_back_only_what_was_there(client):
    _set_balances(client, 10000, 0)
    tx = _buy(client, _accts(client)["emergency"], 15000)
    assert client.delete(f"/api/transactions/{tx}", headers={"Content-Type": "application/json"}).status_code == 200
    assert _balance(client) == 10000   # not $150: the $50 over didn't come from nowhere


def test_removing_a_month_takes_back_money_moved_into_savings(client):
    _set_balances(client, 0, 5000)
    r = client.post("/api/payments", json={"account_id": _accts(client)["hysa"], "date": "2026-11-12", "amount": 5000})
    assert r.status_code == 201, r.text
    assert _balance(client, "hysa") == 10000
    client.post("/api/data/remove-month", json={"month": "2026-11", "confirm": "2026-11"})
    assert _balance(client, "hysa") == 5000


def test_an_overdrawn_account_can_still_be_saved_in_setup(client):
    acct = next(a for a in client.get("/api/state").json()["accounts"] if a["kind"] == "emergency")
    body = {"name": acct["name"], "kind": "emergency", "csv_negative_is_spend": True, "balance": -5000}
    assert client.put(f"/api/accounts/{acct['id']}", json=body).status_code == 200
    assert _balance(client) == -5000
