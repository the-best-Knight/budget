"""Deleting data: one month, all history, a whole household, your own login."""
from app import db
from conftest import PASSWORD


def _ids(client):
    return {a["kind"]: a["id"] for a in client.get("/api/state").json()["accounts"]}


def _buy(client, acct, date, amount=1000, desc="Thing"):
    r = client.post("/api/transactions", json={"date": date, "description": desc, "amount": amount, "account_id": acct})
    assert r.status_code == 201, r.text


def _add(client, name, household="Home", admin=False):
    return client.post("/api/admin/users", json={"username": name, "password": PASSWORD, "household": household, "is_admin": admin})


def _as(client, name):
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": name, "password": PASSWORD}).status_code == 200


def test_remove_a_month_leaves_the_others(client):
    a = _ids(client)
    _buy(client, a["credit"], "2026-10-05")
    _buy(client, a["credit"], "2026-11-05")
    client.post("/api/payments", json={"account_id": a["credit"], "date": "2026-11-20", "amount": 500})
    client.put("/api/months/2026-11", json={"checking_start": 1000, "paycheck1": None, "paycheck2": None})
    r = client.post("/api/data/remove-month", json={"month": "2026-11", "confirm": "2026-11"})
    assert r.status_code == 200 and r.json()["purchases"] == 1
    nov = client.get("/api/state?month=2026-11").json()
    assert nov["transactions"] == [] and nov["month_values"]["checking_start"] is None
    assert len(client.get("/api/state?month=2026-10").json()["transactions"]) == 1


def test_removing_a_month_puts_savings_money_back(client):
    a = _ids(client)
    acct = next(x for x in client.get("/api/state").json()["accounts"] if x["kind"] == "emergency")
    client.put(f"/api/accounts/{acct['id']}", json={"name": acct["name"], "kind": "emergency", "csv_negative_is_spend": True, "balance": 50000})
    _buy(client, a["emergency"], "2026-11-05", 20000)
    client.post("/api/data/remove-month", json={"month": "2026-11", "confirm": "2026-11"})
    st = client.get("/api/state").json()
    assert next(x for x in st["accounts"] if x["kind"] == "emergency")["balance"] == 50000


def test_start_over_keeps_the_setup(client):
    a = _ids(client)
    _buy(client, a["credit"], "2026-11-05")
    cats = len(client.get("/api/state").json()["categories"])
    assert client.post("/api/data/start-over", json={"confirm": "wrong name", "password": PASSWORD}).status_code == 422
    assert client.post("/api/data/start-over", json={"confirm": "Home", "password": "not it"}).status_code == 403
    assert client.post("/api/data/start-over", json={"confirm": "Home"}).status_code == 403
    assert client.post("/api/data/start-over", json={"confirm": " home ", "password": PASSWORD}).status_code == 200
    st = client.get("/api/state?month=2026-11").json()
    assert st["transactions"] == [] and len(st["categories"]) == cats and st["accounts"]


def test_delete_household_needs_the_name_and_password(client):
    _add(client, "partner")
    assert client.post("/api/admin/delete-household", json={"confirm": "Home", "password": "not it"}).status_code == 403
    assert client.post("/api/admin/delete-household", json={"confirm": "Nope", "password": PASSWORD}).status_code == 422
    assert client.post("/api/admin/delete-household", json={"confirm": "Home", "password": PASSWORD}).status_code == 200
    assert client.get("/api/state").status_code == 401                 # signed out: the login is gone
    assert client.get("/api/session").json()["setup_needed"] is True  # the only household, so the server starts fresh
    conn = db.connect()
    left = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "households", "accounts", "categories", "sessions")}
    conn.close()
    assert set(left.values()) == {0}, left


def test_last_admin_cant_strand_other_households(client):
    friend = _add(client, "friend", "Friend's place").json()["id"]
    r = client.post("/api/admin/delete-household", json={"confirm": "Home", "password": PASSWORD})
    assert r.status_code == 409
    boss = _add(client, "boss", "Friend's place", admin=True).json()["id"]   # runs that household, not the server
    assert client.post("/api/admin/delete-household", json={"confirm": "Home", "password": PASSWORD}).status_code == 409
    for uid in (friend, boss):
        assert client.delete(f"/api/admin/users/{uid}", headers={"Content-Type": "application/json"}).status_code == 200
    assert client.post("/api/admin/delete-household", json={"confirm": "Home", "password": PASSWORD}).status_code == 200


def test_delete_my_account(client):
    assert client.post("/api/me/delete", json={"password": PASSWORD}).status_code == 409   # alone in the household
    _add(client, "partner")
    _as(client, "partner")
    assert client.post("/api/me/delete", json={"password": "not it"}).status_code == 403
    assert client.post("/api/me/delete", json={"password": PASSWORD}).status_code == 200
    assert client.get("/api/state").status_code == 401
    assert client.post("/api/login", json={"username": "partner", "password": PASSWORD}).status_code == 401
    _as(client, "admin")
    assert client.get("/api/state").status_code == 200   # the budget is still there for the others


def test_the_only_admin_cant_delete_their_login(client):
    _add(client, "partner")
    assert client.post("/api/me/delete", json={"password": PASSWORD}).status_code == 409


def test_view_only_can_delete_their_own_login_but_not_data(client):
    client.post("/api/admin/users", json={"username": "looker", "password": PASSWORD, "household": "Home", "is_admin": False})
    uid = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == "looker")
    client.put(f"/api/admin/users/{uid}/role", json={"role": "viewer"})
    _as(client, "looker")
    assert client.post("/api/data/remove-month", json={"month": "2026-11", "confirm": "2026-11"}).status_code == 403
    assert client.post("/api/data/start-over", json={"confirm": "Home"}).status_code == 403
    assert client.post("/api/me/delete", json={"password": PASSWORD}).status_code == 200


def test_an_editor_cant_start_over(client):
    _add(client, "partner")   # can edit, not an admin
    _as(client, "partner")
    assert client.post("/api/data/start-over", json={"confirm": "Home", "password": PASSWORD}).status_code == 403


def test_removing_a_month_needs_the_month_typed(client):
    a = _ids(client)
    _buy(client, a["credit"], "2026-11-05")
    assert client.post("/api/data/remove-month", json={"month": "2026-11"}).status_code == 422
    assert client.post("/api/data/remove-month", json={"month": "2026-11", "confirm": "2026-10"}).status_code == 422
    assert len(client.get("/api/state?month=2026-11").json()["transactions"]) == 1
    assert client.post("/api/data/remove-month", json={"month": "2026-11", "confirm": " 2026-11 "}).status_code == 200
