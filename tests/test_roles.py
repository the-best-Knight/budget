from conftest import PASSWORD


def _login(client, name):
    client.post("/api/logout", json={})
    client.cookies.clear()
    assert client.post("/api/login", json={"username": name, "password": PASSWORD}).status_code == 200


def _add(client, name, role):
    r = client.post("/api/admin/users", json={"username": name, "password": PASSWORD, "household": "Home", "role": role})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_view_only_can_look_but_not_change(client):
    _add(client, "viewer", "viewer")
    _login(client, "viewer")
    me = client.get("/api/session").json()["user"]
    assert me["role"] == "viewer"
    assert client.get("/api/state").status_code == 200
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    r = client.post("/api/transactions", json={"date": "2026-11-02", "description": "X", "amount": 100, "account_id": acct})
    assert r.status_code == 403
    assert client.put("/api/settings", json={"emergency": 1, "savings": 1, "goal_emergency": 1, "goal_savings": 1, "plan": 1}).status_code == 403
    # their own look, name and password are still theirs
    assert client.put("/api/me/prefs", json={"theme": "dark", "name": "Viewer"}).status_code == 200
    assert client.post("/api/password", json={"current": PASSWORD, "new": "another long password"}).status_code == 200


def test_editor_can_change_the_budget_but_not_people(client):
    _add(client, "editor", "editor")
    _login(client, "editor")
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    assert client.post("/api/transactions", json={"date": "2026-11-02", "description": "X", "amount": 100, "account_id": acct}).status_code == 201
    assert client.get("/api/admin/users").status_code == 403


def test_admin_changes_roles(client):
    uid = _add(client, "someone", "editor")
    assert client.put(f"/api/admin/users/{uid}/role", json={"role": "viewer"}).status_code == 200
    users = {u["username"]: u for u in client.get("/api/admin/users").json()["users"]}
    assert users["someone"]["role"] == "viewer" and users["admin"]["role"] == "admin"
    assert client.put(f"/api/admin/users/{uid}/role", json={"role": "admin"}).status_code == 200
    assert {u["username"]: u["role"] for u in client.get("/api/admin/users").json()["users"]}["someone"] == "admin"


def test_cant_change_own_role(client):
    me = next(u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "admin")
    assert client.put(f"/api/admin/users/{me['id']}/role", json={"role": "viewer"}).status_code == 409


def test_bad_role_rejected(client):
    uid = _add(client, "someone", "editor")
    assert client.put(f"/api/admin/users/{uid}/role", json={"role": "owner"}).status_code == 422


def test_older_add_user_call_still_works(client):
    r = client.post("/api/admin/users", json={"username": "old", "password": PASSWORD, "household": "Home", "is_admin": True})
    assert {u["username"]: u["role"] for u in client.get("/api/admin/users").json()["users"]}["old"] == "admin"
