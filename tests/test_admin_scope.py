"""Two kinds of admin. The server's admin runs everything; a household admin (like someone invited
to start their own budget) runs only their own household and can't reach anyone else's account."""
from app import db
from conftest import PASSWORD

J = {"Content-Type": "application/json"}


def _as(client, name, password=PASSWORD):
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": name, "password": password}).status_code == 200


def _own_budget(client, name="pat"):
    """The server's admin invites someone to start their own budget, and they join."""
    token = client.post("/api/admin/invites", json={"where": "new"}).json()["token"]
    client.post("/api/logout", json={})
    r = client.post("/api/invite/accept", json={"token": token, "username": name, "password": PASSWORD, "household": "Pat's"})
    assert r.status_code == 200
    me = client.get("/api/session").json()["user"]
    assert me["is_admin"] and not me["server_admin"]


def test_the_first_account_runs_the_server(client):
    assert client.get("/api/session").json()["user"]["server_admin"] is True


def test_a_household_admin_cant_touch_other_households(client):
    home = {u["username"]: u["id"] for u in client.get("/api/admin/users").json()["users"]}
    client.post("/api/admin/users", json={"username": "partner", "password": PASSWORD, "household": "Home"})
    partner = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == "partner")
    _own_budget(client)
    seen = client.get("/api/admin/users").json()
    assert {u["username"] for u in seen["users"]} == {"pat"} and seen["households"] == ["Pat's"]
    for uid in (home["admin"], partner):
        assert client.put(f"/api/admin/users/{uid}/password", json={"password": "taken over now"}).status_code == 404
        assert client.put(f"/api/admin/users/{uid}/role", json={"role": "viewer"}).status_code == 404
        assert client.post(f"/api/admin/users/{uid}/unlock", json={}).status_code == 404
        assert client.post(f"/api/admin/users/{uid}/two-step-off", json={}).status_code == 404
        assert client.delete(f"/api/admin/users/{uid}", headers=J).status_code == 404
    assert client.post("/api/admin/users", json={"username": "mole", "password": PASSWORD, "household": "Home"}).status_code == 403
    assert client.post("/api/admin/users", json={"username": "mole", "password": PASSWORD, "household": "Brand new"}).status_code == 403
    # what runs the whole server
    assert client.post("/api/admin/invites", json={"where": "new"}).status_code == 403
    assert client.put("/api/admin/app-url", json={"url": "https://evil.example"}).status_code == 403
    for path in ("/api/admin/email", "/api/admin/backups"):
        assert client.get(path).status_code == 403
    assert client.post("/api/admin/email/test", json={}).status_code == 403
    _as(client, "admin")   # everything at Home is as it was
    assert client.get("/api/state").status_code == 200
    assert {u["username"] for u in client.get("/api/admin/users").json()["users"]} == {"admin", "partner", "pat"}


def test_a_household_admin_runs_their_own_household(client):
    _own_budget(client)
    r = client.post("/api/admin/users", json={"username": "kid", "password": PASSWORD, "household": "Pat's", "role": "viewer"})
    assert r.status_code == 201
    kid = r.json()["id"]
    assert client.put(f"/api/admin/users/{kid}/role", json={"role": "editor"}).status_code == 200
    assert client.put(f"/api/admin/users/{kid}/password", json={"password": "a fresh password"}).status_code == 200
    assert client.post("/api/admin/invites", json={"where": "mine"}).status_code == 201
    assert client.delete(f"/api/admin/users/{kid}", headers=J).status_code == 200


def test_a_household_admin_cant_change_the_server_admin_in_their_household(client):
    r = client.post("/api/admin/users", json={"username": "spouse", "password": PASSWORD, "household": "Home", "role": "admin"})
    assert r.status_code == 201
    owner = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == "admin")
    _as(client, "spouse")
    assert client.put(f"/api/admin/users/{owner}/password", json={"password": "taken over now"}).status_code == 403
    assert client.delete(f"/api/admin/users/{owner}", headers=J).status_code == 403
    _as(client, "admin")


def test_the_server_admin_still_manages_everyone(client):
    _own_budget(client)
    _as(client, "admin")
    pat = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == "pat")
    assert client.post(f"/api/admin/users/{pat}/unlock", json={}).status_code == 200
    assert client.put(f"/api/admin/users/{pat}/password", json={"password": "reset by the owner"}).status_code == 200


def test_upgrading_keeps_only_the_first_admin_as_the_servers(tmp_path):
    """A v21 database, built from the v21 table layout (not by dropping the column, which some
    SQLite versions can't do for this table's last column), upgrades with one server admin."""
    import re
    v21 = re.sub(r"(totp_step INTEGER NOT NULL DEFAULT -1),[^\n]*\n  server_admin [^\n]*\n  pw_upgrade [^\n]*", r"\1", db.SCHEMA)
    assert "server_admin" not in v21.split("CREATE TABLE IF NOT EXISTS login_events")[0]
    path = str(tmp_path / "v21.db")
    conn = db.connect(path)
    conn.executescript(v21)
    for name, house in (("owner", "Home"), ("friend", "Friend's")):   # the friend: what an invite to their own budget used to make
        hh = conn.execute("INSERT INTO households (name) VALUES (?)", (house,)).lastrowid
        conn.execute("INSERT INTO users (username, household_id, password_hash, is_admin) VALUES (?, ?, 'x', 1)", (name, hh))
    conn.execute("PRAGMA user_version = 21")
    conn.commit(); conn.close()
    conn = db.init(path)
    flags = dict(conn.execute("SELECT username, server_admin FROM users").fetchall())
    conn.close()
    assert flags == {"owner": 1, "friend": 0}


def test_people_who_join_get_a_badge_color_nobody_else_has(client):
    token = client.post("/api/admin/invites", json={"where": "mine", "role": "editor"}).json()["token"]
    other = client.__class__(client.app)
    assert other.post("/api/invite/accept", json={"token": token, "name": "Chris", "username": "chris", "password": PASSWORD}).status_code == 200
    people = client.get("/api/state").json()["people"]
    assert len({p["icon"] for p in people.values()}) == 2
