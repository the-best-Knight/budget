import time

from app import main
from conftest import PASSWORD


def _invite(client, where="mine", role="editor"):
    r = client.post("/api/admin/invites", json={"where": where, "role": role})
    assert r.status_code == 201
    return r.json()["token"]


def _join(client, token, username, **kw):
    client.post("/api/logout", json={})
    return client.post("/api/invite/accept", json={"token": token, "username": username, "password": PASSWORD, **kw})


def test_join_your_household_with_your_own_password(client):
    token = _invite(client)
    seen = client.get(f"/api/invite?token={token}").json()
    assert seen["household"] == "Home" and seen["own"] is False and seen["role"] == "editor"
    assert _join(client, token, "sam", name="Sam").status_code == 200
    me = client.get("/api/session").json()["user"]
    assert me["household"] == "Home" and me["role"] == "editor" and me["prefs"]["name"] == "Sam"
    assert _join(client, token, "sam2").status_code == 404   # one use only


def test_start_your_own_household(client):
    token = _invite(client, where="new")
    assert client.get(f"/api/invite?token={token}").json()["own"] is True
    assert _join(client, token, "pat", name="Pat", household="Home").status_code == 200
    me = client.get("/api/session").json()["user"]
    assert me["household"] == "Home 2" and me["is_admin"]   # never joined to someone else's "Home"
    st = client.get("/api/state").json()
    assert not any(t["description"] for t in st["transactions"])   # a fresh, empty budget


def test_invites_expire_and_can_be_cancelled(client, monkeypatch):
    token = _invite(client)
    inv = client.get("/api/admin/invites").json()["invites"]
    assert len(inv) == 1
    assert client.delete(f"/api/admin/invites/{inv[0]['id']}", headers={"Content-Type": "application/json"}).status_code == 200
    assert client.get(f"/api/invite?token={token}").status_code == 404
    token = _invite(client)
    real = main.time.time
    monkeypatch.setattr(main.time, "time", lambda: real() + 8 * 24 * 3600)
    assert client.get(f"/api/invite?token={token}").status_code == 404


def test_guessing_invite_links_gets_locked(client):
    client.post("/api/logout", json={})
    from app import auth
    codes = [client.get(f"/api/invite?token=guess{i}xxxxxxxxxxxxxxxx").status_code for i in range(auth.IP_MAX + 1)]
    assert set(codes[:-1]) == {404} and codes[-1] == 429   # this device is slowed down, nobody else is


def test_setup_asks_for_a_name_and_a_good_code(anon):
    from app import auth
    r = anon.post("/api/setup", json={"code": "WRONG", "household": "Ian's budget", "name": "Ian", "username": "ian", "password": PASSWORD})
    assert r.status_code == 403 and "Run the command again" in r.json()["detail"]
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Ian's budget", "name": "Ian", "username": "ian", "password": PASSWORD})
    assert r.status_code == 200
    assert anon.get("/api/session").json()["user"]["prefs"]["name"] == "Ian"


def test_guide_remembers_where_you_left_off(client):
    assert client.put("/api/guide/step", json={"step": "bills"}).status_code == 200
    assert client.get("/api/state").json()["settings"]["guide_step"] == "bills"


def test_pick_how_long_a_link_works(client, monkeypatch):
    r = client.post("/api/admin/invites", json={"where": "mine", "days": 1}).json()
    assert r["expires_at"] - time.time() < 24 * 3600 + 5
    assert client.post("/api/admin/invites", json={"where": "mine", "days": 365}).status_code == 422
    real = main.time.time
    monkeypatch.setattr(main.time, "time", lambda: real() + 25 * 3600)
    assert client.get(f"/api/invite?token={r['token']}").status_code == 404


def test_the_app_address_is_saved_and_checked(client):
    assert client.put("/api/admin/app-url", json={"url": "https://budget.example.com/"}).json()["url"] == "https://budget.example.com"
    assert client.get("/api/admin/app-url").json()["url"] == "https://budget.example.com"
    assert client.put("/api/admin/app-url", json={"url": "http://192.168.1.20:8000"}).status_code == 200
    assert client.put("/api/admin/app-url", json={"url": "javascript:alert(1)"}).status_code == 422


def test_a_taken_username_does_not_use_up_the_link(client):
    token = _invite(client)
    assert _join(client, token, "admin").status_code == 409
    assert _join(client, token, "sam").status_code == 200
    assert _join(client, token, "sam2").status_code == 404


def test_link_works_from_a_browser_signed_in_as_someone_else(client):
    token = _invite(client)
    r = client.post("/api/invite/accept", json={"token": token, "username": "sam", "password": PASSWORD})
    assert r.status_code == 200
    assert client.get("/api/session").json()["user"]["username"] == "sam"
