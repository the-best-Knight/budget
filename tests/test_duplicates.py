"""Two people can both add the same purchase. The second one asks first."""
from tests.test_api import credit_account


def _add(client, acct, day, amount=2350, **more):
    return client.post("/api/transactions", json={"date": f"2026-12-{day:02d}", "description": "Chipotle",
                                                  "amount": amount, "account_id": acct, **more})


def test_same_amount_within_three_days_asks_first(client):
    acct = credit_account(client)["id"]
    assert _add(client, acct, 4).status_code == 201
    again = _add(client, acct, 6)
    assert again.status_code == 409 and "Chipotle on Dec 4" in again.json()["detail"]
    assert _add(client, acct, 6, duplicate_ok=True).status_code == 201


def test_different_amount_or_far_apart_just_adds(client):
    acct = credit_account(client)["id"]
    assert _add(client, acct, 4).status_code == 201
    assert _add(client, acct, 4, amount=2351).status_code == 201
    assert _add(client, acct, 8).status_code == 201


def test_a_split_purchase_matches_on_its_total(client):
    acct = credit_account(client)["id"]
    cats = [c["id"] for c in client.get("/api/state").json()["categories"]][:2]
    tx = _add(client, acct, 4).json()["id"]
    parts = [{"amount": 2000, "category_id": cats[0]}, {"amount": 350, "category_id": cats[1]}]
    assert client.post(f"/api/transactions/{tx}/split", json={"parts": parts}).status_code == 200
    assert _add(client, acct, 4).status_code == 409
    assert _add(client, acct, 4, amount=350).status_code == 201   # one part's amount alone isn't a match


def test_it_says_who_added_it(client):
    from conftest import PASSWORD
    acct = credit_account(client)["id"]
    assert client.get("/api/state").json()["people"] == {}   # one person: nobody needs telling
    client.put("/api/me/prefs", json={"name": "Ian"})
    assert client.post("/api/admin/users", json={"username": "sam", "password": PASSWORD, "household": "Home", "role": "editor"}).status_code < 300
    assert _add(client, acct, 4).status_code == 201
    assert "You added Chipotle on Dec 4" in _add(client, acct, 4).json()["detail"]
    client.post("/api/login", json={"username": "sam", "password": PASSWORD})
    assert "Ian added Chipotle on Dec 4" in _add(client, acct, 5).json()["detail"]
    st = client.get("/api/state?month=2026-12").json()
    tx = next(t for t in st["transactions"] if t["description"] == "Chipotle")
    assert st["people"][str(tx["added_by"])]["name"] == "Ian" and set(p["name"] for p in st["people"].values()) == {"Ian", "sam"}
