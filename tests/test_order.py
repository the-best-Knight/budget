import pytest


def _ids(client, kind):
    return [x["id"] for x in client.get("/api/state").json()[kind]]


@pytest.mark.parametrize("kind", ["accounts", "categories"])
def test_drag_order_is_saved(client, kind):
    ids = _ids(client, kind)
    new = ids[::-1]
    assert client.put(f"/api/order/{kind}", json={"ids": new}).status_code == 200
    assert _ids(client, kind) == new


@pytest.mark.parametrize("bad", ["duplicate", "foreign"])
def test_order_must_list_every_row_once(client, bad):
    ids = _ids(client, "accounts")
    client.post("/api/admin/users", json={"username": "friend", "password": "correct horse battery", "household": "Other"})
    body = {"duplicate": ids + ids[:1], "foreign": ids[:-1] + [9999]}[bad]
    assert client.put("/api/order/accounts", json={"ids": body}).status_code == 422
    assert _ids(client, "accounts") == ids


def test_only_accounts_and_categories(client):
    assert client.put("/api/order/rules", json={"ids": []}).status_code == 422


def test_a_partial_order_keeps_the_rest_after(client):
    ids = _ids(client, "accounts")
    assert client.put("/api/order/accounts", json={"ids": [ids[2], ids[0]]}).status_code == 200
    assert _ids(client, "accounts") == [ids[2], ids[0]] + [i for i in ids if i not in (ids[2], ids[0])]
