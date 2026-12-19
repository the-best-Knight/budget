from tests.test_split_search import _add, _cats

J = {"Content-Type": "application/json"}


def _walmart(client):
    return [t for t in client.get("/api/state?month=2026-11").json()["transactions"] if t["description"] == "Walmart"]


def _split(client):
    cats = _cats(client)
    tx = _add(client, "Walmart", 6000, cat=cats["Groceries & Food"])
    r = client.post(f"/api/transactions/{tx}/split", json={"parts": [
        {"amount": 1000, "category_id": cats["Groceries & Food"]}, {"amount": 2000, "category_id": cats["Shopping & Household"]},
        {"amount": 3000, "category_id": cats["Fuel"]}]})
    assert r.status_code == 200, r.text
    assert len(_walmart(client)) == 3
    return tx


def test_deleting_the_first_part_removes_the_whole_split_purchase(client):
    tx = _split(client)
    assert client.delete(f"/api/transactions/{tx}", headers=J).status_code == 200
    assert _walmart(client) == []


def test_deleting_any_part_removes_the_whole_split_purchase(client):
    tx = _split(client)
    other = next(t["id"] for t in _walmart(client) if t["id"] != tx)
    assert client.delete(f"/api/transactions/{other}", headers=J).status_code == 200
    assert _walmart(client) == []


def test_deleting_a_plain_purchase_leaves_others_alone(client):
    _split(client)
    lone = _add(client, "Target", 500)
    assert client.delete(f"/api/transactions/{lone}", headers=J).status_code == 200
    assert len(_walmart(client)) == 3
