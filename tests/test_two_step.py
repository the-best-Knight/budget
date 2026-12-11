import time

from app import auth
from conftest import PASSWORD


def _turn_on(client):
    r = client.post("/api/me/two-step/start", json={"password": PASSWORD}).json()
    assert r["uri"].startswith("otpauth://totp/Budget:admin?") and r["qr"] and set(r["qr"][0]) <= {"0", "1"}
    codes = client.post("/api/me/two-step/confirm", json={"code": auth.totp_now(r["secret"])}).json()["backup_codes"]
    return r["secret"], codes


def test_code_math_matches_the_rfc():
    # RFC 6238 test secret "12345678901234567890", time 59 -> 94287082 (last 6 digits: 287082)
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert auth.totp_now(secret, at=59) == "287082"


def test_sign_in_needs_the_code(client, monkeypatch):
    secret, _ = _turn_on(client)
    client.post("/api/logout", json={})
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json()
    assert r["two_step"] and "ok" not in r
    assert client.get("/api/state").status_code == 401   # not signed in yet
    assert client.post("/api/login/code", json={"ticket": r["ticket"], "code": "000000"}).status_code == 401
    later = time.time() + 31   # a fresh code (the one used to confirm can't be reused)
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert client.post("/api/login/code", json={"ticket": r["ticket"], "code": auth.totp_now(secret, at=later)}).status_code == 200
    assert client.get("/api/state").status_code == 200


def test_a_code_works_only_once(client):
    secret, _ = _turn_on(client)
    client.post("/api/logout", json={})
    code = auth.totp_now(secret)   # same step as the confirm: already used
    t = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json()["ticket"]
    assert client.post("/api/login/code", json={"ticket": t, "code": code}).status_code == 401


def test_backup_codes_work_once(client):
    _, codes = _turn_on(client)
    assert len(codes) == 10
    client.post("/api/logout", json={})
    t = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json()["ticket"]
    assert client.post("/api/login/code", json={"ticket": t, "code": codes[0].upper()}).status_code == 200
    client.post("/api/logout", json={})
    t = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json()["ticket"]
    assert client.post("/api/login/code", json={"ticket": t, "code": codes[0]}).status_code == 401


def test_wrong_codes_lock_the_account(client):
    _turn_on(client)
    client.post("/api/logout", json={})
    t = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json()["ticket"]
    for _ in range(5):
        client.post("/api/login/code", json={"ticket": t, "code": "123456"})
    assert client.post("/api/login/code", json={"ticket": t, "code": "123456"}).status_code == 429


def test_turning_off_needs_the_password_and_admin_can_help(client):
    _turn_on(client)
    assert client.post("/api/me/two-step/off", json={"password": "wrong password!"}).status_code == 403
    me = next(u for u in client.get("/api/admin/users").json()["users"] if u["username"] == "admin")
    assert me["two_step"] is True
    assert client.post(f"/api/admin/users/{me['id']}/two-step-off", json={}).status_code == 200
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json() == {"ok": True}


def test_a_used_code_is_remembered_in_the_database(client):
    """So a restart can't forget it and let the same code in again."""
    from app import db
    secret, _ = _turn_on(client)
    conn = db.connect()
    step = conn.execute("SELECT totp_step FROM users WHERE username = 'admin'").fetchone()[0]
    assert step == int(time.time() // auth.TOTP_STEP) or step == int(time.time() // auth.TOTP_STEP) - 1
    uid = conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
    assert auth.totp_ok(secret, auth.totp_now(secret), uid, conn=conn) is False   # what a restarted server would see
    conn.close()


def test_an_older_database_gets_the_new_column(tmp_path):
    from app import db
    path = str(tmp_path / "v20.db")
    db.init(path).close()
    conn = db.connect(path)
    conn.execute("ALTER TABLE users DROP COLUMN totp_step")
    conn.execute("PRAGMA user_version = 20")
    conn.commit(); conn.close()
    conn = db.init(path)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(users)")]
    assert "totp_step" in cols and conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    conn.close()


def test_turning_two_step_on_or_off_signs_out_other_devices(client):
    from app import auth as a
    phone = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).cookies.get(a.COOKIE)
    laptop = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).cookies.get(a.COOKIE)
    client.cookies.clear(); client.cookies.set(a.COOKIE, laptop)
    _turn_on(client)
    assert client.get("/api/state").status_code == 200              # this device stays in
    client.cookies.clear(); client.cookies.set(a.COOKIE, phone)
    assert client.get("/api/state").status_code == 401              # the other one is out
    client.cookies.clear(); client.cookies.set(a.COOKIE, laptop)
    other = client.post("/api/login", json={"username": "admin", "password": PASSWORD}).json()
    assert other.get("two_step")                                    # a new sign-in now needs the code
    client.cookies.clear(); client.cookies.set(a.COOKIE, laptop)
    assert client.post("/api/me/two-step/off", json={"password": PASSWORD}).status_code == 200
    assert client.get("/api/state").status_code == 200
