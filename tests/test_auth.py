import pytest
from app import auth, db
from conftest import PASSWORD


# ---------- first-run setup ----------
def test_nothing_works_before_setup(anon):
    s = anon.get("/api/session").json()
    assert s.pop("build")   # the app's version stamp
    assert s.pop("version") == "1.1.0"
    assert s.pop("email_reset") is False   # no email set up
    assert s.pop("sso") is None   # no identity provider set up
    assert s == {"mode": "password", "setup_needed": True, "user": None, "error": None}
    assert anon.get("/api/state").status_code == 401
    assert anon.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 401


def test_setup_needs_the_code_from_the_log(anon):
    r = anon.post("/api/setup", json={"code": "WRONG-CODE", "household": "Home", "username": "admin", "password": PASSWORD})
    assert r.status_code == 403
    assert anon.get("/api/session").json()["setup_needed"] is True


def test_setup_code_is_not_case_sensitive(anon):
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE.lower(), "household": "Home", "username": "admin", "password": PASSWORD})
    assert r.status_code == 200


def test_setup_makes_an_admin_and_logs_in(client):
    s = client.get("/api/session").json()
    assert s["setup_needed"] is False
    assert {k: s["user"][k] for k in ("username", "is_admin", "household")} == {"username": "admin", "is_admin": True, "household": "Home"}
    assert client.get("/api/state").status_code == 200


def test_setup_only_once(client):
    r = client.post("/api/setup", json={"code": "ANYTHING", "household": "Other", "username": "evil", "password": PASSWORD})
    assert r.status_code == 409


def test_setup_rejects_short_password(anon):
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Home", "username": "admin", "password": "short"})
    assert r.status_code == 422


def use(client, token):
    """Switch the test client to another session token."""
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, token)


# ---------- passwords and sessions ----------
def test_password_is_hashed_not_stored(client):
    conn = db.connect()
    stored = conn.execute("SELECT password_hash FROM users WHERE username = 'admin'").fetchone()[0]
    tokens = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
    conn.close()
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert auth.verify_password(PASSWORD, stored) and not auth.verify_password("nope", stored)
    assert client.cookies.get(auth.COOKIE) not in tokens          # only the SHA-256 is kept


def test_logout_then_login(client):
    old = client.cookies.get(auth.COOKIE)
    client.post("/api/logout", json={})
    assert client.get("/api/state").status_code == 401
    use(client, old)                          # the old token is dead server-side too
    assert client.get("/api/state").status_code == 401
    assert client.post("/api/login", json={"username": "ADMIN", "password": PASSWORD}).status_code == 200
    assert client.get("/api/state").status_code == 200


def test_wrong_password_then_lockout(client):
    client.post("/api/logout", json={})
    for _ in range(auth.MAX_FAILURES):
        assert client.post("/api/login", json={"username": "admin", "password": "wrong password"}).status_code == 401
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 429                                   # locked even with the right password


def test_unknown_user_and_wrong_password_look_the_same(client):
    a = client.post("/api/login", json={"username": "nobody", "password": "x" * 12})
    b = client.post("/api/login", json={"username": "admin", "password": "x" * 12})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_cookie_flags(anon):
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Home", "username": "admin", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie                                 # plain http://localhost only


@pytest.mark.parametrize("headers", [
    {"Host": "budget.example.org", "X-Forwarded-Proto": "https"},     # through cloudflared
    {"Host": "budget.example.org", "Cf-Visitor": '{"scheme":"https"}'},
])
def test_cookie_is_secure_over_https(client, headers):
    client.post("/api/logout", json={})
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD}, headers=headers)
    assert "secure" in r.headers["set-cookie"].lower()


def test_login_works_over_plain_http_on_the_lan(client):
    client.post("/api/logout", json={})
    lan = {"Host": "192.168.1.50:8000", "Origin": "http://192.168.1.50:8000"}
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD}, headers=lan)
    assert r.status_code == 200 and "secure" not in r.headers["set-cookie"].lower()
    assert client.get("/api/state", headers=lan).status_code == 200


def test_change_password_signs_out_other_devices(client):
    first = client.cookies.get(auth.COOKIE)
    second = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).cookies.get(auth.COOKIE)
    use(client, first)
    r = client.post("/api/password", json={"current": "wrong one", "new": "another good password"})
    assert r.status_code == 403
    assert client.post("/api/password", json={"current": PASSWORD, "new": "another good password"}).status_code == 200
    assert client.get("/api/state").status_code == 200            # this device stays in
    use(client, second)
    assert client.get("/api/state").status_code == 401            # the other one is out


# ---------- admin ----------
def add(client, name, household="Home", admin=False):
    return client.post("/api/admin/users", json={"username": name, "password": PASSWORD, "household": household, "is_admin": admin})


def test_admin_adds_people_and_households(client):
    assert add(client, "partner").status_code == 201
    assert add(client, "friend", "Friend's place").status_code == 201
    assert add(client, "partner").status_code == 409
    data = client.get("/api/admin/users").json()
    assert data["households"] == ["Friend's place", "Home"]
    assert {u["username"]: u["household"] for u in data["users"]} == {"admin": "Home", "partner": "Home", "friend": "Friend's place"}


def test_same_household_shares_a_budget(client):
    add(client, "partner")
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    client.post("/api/transactions", json={"date": "2026-11-02", "description": "ALDI", "amount": 500, "account_id": acct})
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "partner", "password": PASSWORD})
    assert len(client.get("/api/state?month=2026-11").json()["transactions"]) == 1


def test_non_admin_cannot_manage_people(client):
    add(client, "partner")
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "partner", "password": PASSWORD})
    assert client.get("/api/admin/users").status_code == 403
    assert add(client, "sneaky").status_code == 403


def test_admin_reset_signs_them_out(client):
    uid = add(client, "partner").json()["id"]
    assert client.put(f"/api/admin/users/{uid}/password", json={"password": "brand new password"}).status_code == 200
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": "partner", "password": PASSWORD}).status_code == 401
    assert client.post("/api/login", json={"username": "partner", "password": "brand new password"}).status_code == 200


def test_admin_cannot_remove_self(client):
    me = [u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "admin"][0]
    assert client.delete(f"/api/admin/users/{me['id']}", headers={"Content-Type": "application/json"}).status_code == 409


def test_removed_user_is_signed_out(client):
    uid = add(client, "partner").json()["id"]
    admin_cookie = client.cookies.get(auth.COOKIE)
    client.post("/api/login", json={"username": "partner", "password": PASSWORD})
    partner_cookie = client.cookies.get(auth.COOKIE)
    use(client, admin_cookie)
    assert client.delete(f"/api/admin/users/{uid}", headers={"Content-Type": "application/json"}).status_code == 200
    use(client, partner_cookie)
    assert client.get("/api/state").status_code == 401


def test_bad_usernames(client):
    assert add(client, "a").status_code == 422
    assert add(client, "has space").status_code == 422


def test_the_page_names_its_build(anon):
    page = anon.get("/").text
    build = anon.get("/api/session").json()["build"]
    assert f'<meta name="build" content="{build}">' in page
    assert f"/static/app.js?v={build}" in page and f"/static/app.css?v={build}" in page
    assert anon.get("/api/session").headers["X-Build"] == build
