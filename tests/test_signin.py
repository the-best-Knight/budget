import time

from app import auth, db
from conftest import PASSWORD


def _fail(c, name="admin", n=1):
    for _ in range(n):
        assert c.post("/api/login", json={"username": name, "password": "wrong password!"}).status_code == 401


def test_lock_gets_longer_and_survives_a_restart(client, monkeypatch):
    client.post("/api/logout", json={})
    _fail(client, n=5)
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 429 and "15 minutes" in r.json()["detail"]
    # the lock is in the database, not in memory: a fresh connection still sees it
    conn = db.connect()
    assert auth.locked_until(conn, "admin") > time.time()
    # 15 minutes later it opens; five more wrong tries lock it for an hour
    real = time.time
    monkeypatch.setattr(auth.time, "time", lambda: real() + 16 * 60)
    _fail(client, n=5)
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 429 and "1 hour" in r.json()["detail"]


def test_a_good_sign_in_resets_the_count(client):
    client.post("/api/logout", json={})
    _fail(client, n=4)
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
    client.post("/api/logout", json={})
    _fail(client, n=4)
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200


def test_unknown_names_lock_the_same_way(anon, client):
    client.post("/api/logout", json={})
    _fail(client, name="nobody-here", n=5)
    r = client.post("/api/login", json={"username": "nobody-here", "password": "x" * 12})
    assert r.status_code == 429   # can't tell a real account from a made-up one


def test_one_device_trying_many_names_is_slowed(client):
    client.post("/api/logout", json={})
    for i in range(auth.IP_MAX):
        _fail(client, name=f"guess{i}")
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 429 and "device" in r.json()["detail"]


def test_admin_unlocks_and_sees_the_lock(client):
    client.post("/api/admin/users", json={"username": "sam", "password": PASSWORD, "household": "Home", "role": "editor"})
    sam = next(u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "sam")
    for _ in range(5):
        client.post("/api/login", json={"username": "sam", "password": "wrong password!"})
    admin = next(u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "sam")
    assert admin["locked_for"] == "15 minutes"
    assert client.post(f"/api/admin/users/{sam['id']}/unlock", json={}).status_code == 200
    assert next(u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "sam")["locked_for"] is None


def test_recent_sign_ins_list_good_and_bad(client):
    client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    client.post("/api/login", json={"username": "admin", "password": "wrong password!"})
    rows = client.get("/api/me/signins").json()["signins"]
    assert [r["result"] for r in rows[:2]] == [0, 1]
