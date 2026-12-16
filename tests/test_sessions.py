"""Sessions: an idle limit and a hard limit, a recent password before sensitive actions, and a
new session token after a password or role change."""
import time

from app import auth, db
from conftest import PASSWORD

H = {"Content-Type": "application/json"}


def _age(column, seconds):
    c = db.connect(); c.execute(f"UPDATE sessions SET {column} = {column} - ?", (seconds,)); c.commit(); c.close()


def _token(client):
    return client.cookies.get(auth.COOKIE) or client.cookies.get(auth.SECURE_COOKIE)


def test_idle_sessions_end(client):
    _age("last_seen", auth.SESSION_IDLE - 60)
    assert client.get("/api/session").json()["user"] is not None   # still inside the limit, and now fresh again
    _age("last_seen", auth.SESSION_IDLE + 60)
    assert client.get("/api/session").json()["user"] is None


def test_the_hard_limit_holds_however_active(client):
    _age("expires_at", auth.SESSION_SECONDS)
    assert client.get("/api/session").json()["user"] is None


def test_server_admin_changes_need_a_recent_password(client):
    _age("auth_at", auth.REAUTH_SECONDS + 60)
    assert client.get("/api/admin/backups").status_code == 200   # looking is fine
    r = client.delete("/api/admin/email", headers=H)
    assert r.status_code == 428 and "password" in r.json()["detail"]
    assert client.get("/api/me/recent").json() == {"recent": False}
    assert client.post("/api/me/confirm", json={"password": "not it at all"}).status_code == 403
    assert client.post("/api/me/confirm", json={"password": PASSWORD}).status_code == 200
    assert client.get("/api/me/recent").json() == {"recent": True}
    assert client.delete("/api/admin/email", headers=H).status_code == 200


def test_export_needs_a_recent_password(client):
    assert client.get("/api/export").status_code == 200   # just signed in
    _age("auth_at", auth.REAUTH_SECONDS + 60)
    assert client.get("/api/export").status_code == 428


def test_wrong_confirm_tries_count_toward_the_lock(client):
    for _ in range(12):
        r = client.post("/api/me/confirm", json={"password": "still not it"})
        if r.status_code == 429:
            break
    assert r.status_code == 429


def test_a_password_change_issues_a_new_token(client):
    before = _token(client)
    r = client.post("/api/password", json={"current": PASSWORD, "new": PASSWORD + " again"})
    assert r.status_code == 200
    after = _token(client)
    assert after and after != before
    c = db.connect()
    assert c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1   # only the new one
    c.close()
    assert client.get("/api/session").json()["user"]["username"] == "admin"


def test_a_role_change_signs_that_person_out(client):
    token = client.post("/api/admin/invites", json={"where": "mine", "role": "editor"}).json()["token"]
    other = client.__class__(client.app, base_url="http://localhost")
    assert other.post("/api/invite/accept", json={"token": token, "username": "pat", "password": PASSWORD}).status_code == 200
    pat = db.connect().execute("SELECT id FROM users WHERE username = 'pat'").fetchone()[0]
    assert client.put(f"/api/admin/users/{pat}/role", json={"role": "viewer"}).status_code == 200
    assert other.get("/api/session").json()["user"] is None


def test_an_upgrade_signs_nobody_out(tmp_path):
    """Sessions from before last_seen existed count as seen at upgrade time."""
    path = str(tmp_path / "old.db")
    conn = db.init(path)
    conn.execute("INSERT INTO households (name) VALUES ('Home')")
    conn.execute("INSERT INTO users (username, household_id) VALUES ('a', 1)")
    conn.execute("CREATE TABLE s2 AS SELECT token_hash, user_id, expires_at FROM sessions")
    conn.execute("DROP TABLE sessions"); conn.execute("ALTER TABLE s2 RENAME TO sessions")
    conn.execute("INSERT INTO sessions VALUES ('x', 1, ?)", (int(time.time()) + 3600,)); conn.commit()
    db.migrate(conn)
    assert conn.execute("SELECT last_seen FROM sessions").fetchone()[0] > time.time() - 60
    conn.close()
