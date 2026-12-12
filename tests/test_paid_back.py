"""Someone's paying me back: the part coming back moves into a "Paid back" category that doesn't count
toward the budget. The card still owes the full amount, and nobody has to log the money that comes back."""
from test_split_search import _acct, _add, _cats, _spent

J = {"Content-Type": "application/json"}


def _parts(client, root, month="2026-11"):
    txs = client.get(f"/api/state?month={month}").json()["transactions"]
    rows = sorted((t for t in txs if t["id"] == root or t["split_id"] == root), key=lambda t: t["id"])   # your share first
    return [(t["amount"], t["category_id"]) for t in rows]


def _card_total(client, month="2026-11"):
    card = _acct(client)
    return sum(t["amount"] for t in client.get(f"/api/state?month={month}").json()["transactions"] if t["account_id"] == card)


def _paid_back_cat(client):
    cats = [c for c in client.get("/api/state").json()["categories"] if c["name"] == "Paid back"]
    assert len(cats) == 1 and not cats[0]["counts"]
    return cats[0]["id"]


def test_half_paid_back_counts_only_your_share(client):
    dining = _cats(client)["Dining Out"]
    tx = _add(client, "Olive Garden", 8000, cat=dining)
    r = client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 4000})
    assert r.status_code == 200, r.text
    pb = _paid_back_cat(client)
    assert _parts(client, tx) == [(4000, dining), (4000, pb)]
    assert _spent(client, "Dining Out") == 4000
    assert _card_total(client) == 8000   # the card still owes all of it


def test_all_paid_back_counts_nothing(client):
    dining = _cats(client)["Dining Out"]
    tx = _add(client, "Olive Garden", 8000, cat=dining)
    assert client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 8000}).status_code == 200
    assert _parts(client, tx) == [(8000, _paid_back_cat(client))]
    assert _spent(client, "Dining Out") == 0
    assert _card_total(client) == 8000


def test_change_it_then_take_it_back(client):
    dining = _cats(client)["Dining Out"]
    tx = _add(client, "Olive Garden", 8000, cat=dining)
    client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 4000})
    client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 2000})
    assert _parts(client, tx) == [(6000, dining), (2000, _paid_back_cat(client))]
    client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 0})
    assert _parts(client, tx) == [(8000, dining)]
    assert _spent(client, "Dining Out") == 8000


def test_an_automatic_category_stays_automatic(client):
    tx = _add(client, "Chipotle", 3000)   # no category picked: a rule files it under Dining Out
    client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 1000})
    assert _parts(client, tx) == [(2000, None), (1000, _paid_back_cat(client))]
    assert _spent(client, "Dining Out") == 2000


def test_one_paid_back_category_for_the_household(client):
    dining = _cats(client)["Dining Out"]
    for name, amount in (("Olive Garden", 5000), ("Texas Roadhouse", 6000)):
        tx = _add(client, name, amount, cat=dining)
        assert client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 2500}).status_code == 200
    _paid_back_cat(client)   # asserts there's exactly one


def test_what_it_refuses(client):
    cats = _cats(client)
    tx = _add(client, "Olive Garden", 8000, cat=cats["Dining Out"])
    assert client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 9000}).status_code == 422   # more than you paid
    assert client.post(f"/api/transactions/{tx}/paid-back", json={"amount": -100}).status_code == 422
    refund = _add(client, "Return", -2000, cat=cats["Shopping & Household"])
    assert client.post(f"/api/transactions/{refund}/paid-back", json={"amount": 1000}).status_code == 422
    walmart = _add(client, "Walmart", 6000, cat=cats["Groceries & Food"])
    client.post(f"/api/transactions/{walmart}/split", json={"parts": [
        {"amount": 4000, "category_id": cats["Groceries & Food"]}, {"amount": 2000, "category_id": cats["Shopping & Household"]}]})
    r = client.post(f"/api/transactions/{walmart}/paid-back", json={"amount": 1000})
    assert r.status_code == 409 and "split" in r.json()["detail"]
    assert client.post("/api/transactions/99999/paid-back", json={"amount": 100}).status_code == 404


def _income(client, month="2026-11"):
    return [(r["amount"], r["source"]) for r in client.get(f"/api/state?month={month}").json()["overview"]["received"]]


def test_paid_back_more_than_it_cost(client):
    """A friend sends $70 for a $62.04 pizza: all of it is paid back, and the extra $7.96 is income."""
    dining = _cats(client)["Dining Out"]
    tx = _add(client, "Dion's Pizza", 6204, cat=dining)
    assert client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 7000}).status_code == 422   # only when asked
    r = client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 7000, "extra_as_income": True})
    assert r.status_code == 200, r.text
    assert _parts(client, tx) == [(6204, _paid_back_cat(client))]
    assert _spent(client, "Dining Out") == 0
    assert _income(client) == [(796, "Dion's Pizza (extra paid back)")]
    assert r.json()["income_id"]
    assert _card_total(client) == 6204


def test_extra_as_income_is_ignored_when_it_fits(client):
    dining = _cats(client)["Dining Out"]
    tx = _add(client, "Dion's Pizza", 6204, cat=dining)
    r = client.post(f"/api/transactions/{tx}/paid-back", json={"amount": 3000, "extra_as_income": True})
    assert r.status_code == 200 and r.json().get("income_id") is None
    assert _income(client) == []
