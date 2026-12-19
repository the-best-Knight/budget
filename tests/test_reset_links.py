"""Getting back in without email: the admin makes a one-time reset link and sends it however they
like, and security alerts wait in the app until they're seen. Email stays optional."""
import time

import pytest

from app import auth, db, mail
from conftest import PASSWORD

NEW = "a brand new password here"


def _as(client, name, password=PASSWORD):
    client.post("/api/logout", json={})
    return client.post("/api/login", json={"username": name, "password": password})


def _add(client, name="partner", role="editor"):
    assert client.post("/api/admin/users", json={"username": name, "password": PASSWORD, "household": "Home"}).status_code == 201
    uid = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == name)
    if role != "editor":
        assert client.put(f"/api/admin/users/{uid}/role", json={"role": role}).status_code == 200
    return uid


def _link(client, uid):
    r = client.post(f"/api/admin/users/{uid}/reset-link", json={})
    assert r.status_code == 200, r.text
    assert r.json()["hours"] == 24
    return r.json()["token"]


def test_an_admin_link_resets_a_password_without_email(client):
    assert not mail.reset_ready()
    uid = _add(client)
    token = _link(client, uid)
    client.post("/api/logout", json={})
    assert client.post("/api/password/reset", json={"token": token, "password": NEW}).status_code == 200
    assert _as(client, "partner").status_code == 401
    assert _as(client, "partner", NEW).status_code == 200
    # once only
    client.post("/api/logout", json={})
    r = client.post("/api/password/reset", json={"token": token, "password": "another fresh password"})
    assert r.status_code == 400 and "admin" in r.json()["detail"]


def test_a_new_link_cancels_the_old_one(client):
    uid = _add(client)
    old, new = _link(client, uid), _link(client, uid)
    assert old != new
    assert client.post("/api/password/reset", json={"token": old, "password": NEW}).status_code == 400
    assert client.post("/api/password/reset", json={"token": new, "password": NEW}).status_code == 200


def test_links_expire_after_a_day(client, monkeypatch):
    uid = _add(client)
    token = _link(client, uid)
    later = time.time() + 24 * 3600 + 5
    monkeypatch.setattr(time, "time", lambda: later)
    assert client.post("/api/password/reset", json={"token": token, "password": NEW}).status_code == 400


def test_only_the_token_hash_is_kept_and_the_log_says_who_made_it(client):
    uid = _add(client)
    token = _link(client, uid)
    conn = db.connect()
    try:
        stored = [r[0] for r in conn.execute("SELECT token_hash FROM password_resets WHERE user_id = ?", (uid,))]
        assert token not in stored and len(stored) == 1
    finally:
        conn.close()
    events = [e["event"] for e in client.get("/api/admin/security-log").json()["events"]]
    assert "Made a password reset link for partner" in events


def test_who_can_make_a_link(client):
    me = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == "admin")
    assert client.post(f"/api/admin/users/{me}/reset-link", json={}).status_code == 400   # your own: change it in Settings
    assert client.post("/api/admin/users/99999/reset-link", json={}).status_code == 404
    target = _add(client)
    _add(client, "viewer", "viewer")
    _add(client, "editor2")
    for who in ("viewer", "editor2"):
        assert _as(client, who).status_code == 200
        assert client.post(f"/api/admin/users/{target}/reset-link", json={}).status_code == 403


def test_a_household_admin_cant_make_links_for_other_households(client):
    partner = _add(client)
    token = client.post("/api/admin/invites", json={"where": "new"}).json()["token"]
    client.post("/api/logout", json={})
    assert client.post("/api/invite/accept", json={"token": token, "username": "pat", "password": PASSWORD,
                                                   "household": "Pat's"}).status_code == 200
    assert client.post(f"/api/admin/users/{partner}/reset-link", json={}).status_code == 404


def test_not_with_cloudflare_access(client, monkeypatch):
    uid = _add(client)
    monkeypatch.setattr(auth, "MODE", "cloudflare")
    assert client.post(f"/api/admin/users/{uid}/reset-link", json={}).status_code in (401, 404)


def test_the_email_prompt_is_gone(client):
    assert "email_ask" not in client.get("/api/session").json()["user"]
    assert client.post("/api/admin/email/later", json={}).status_code in (404, 405)


# ---------- alerts in the app ----------
def test_a_lockout_waits_in_the_app_until_seen(client):
    _add(client)
    client.post("/api/logout", json={})
    for _ in range(auth.MAX_FAILURES):
        client.post("/api/login", json={"username": "partner", "password": "wrong password!!"})
    conn = db.connect()
    try:
        conn.execute("DELETE FROM login_events")   # let them back in for the test
        conn.commit()
    finally:
        conn.close()
    assert _as(client, "partner").status_code == 200
    notes = client.get("/api/session").json()["user"]["notices"]
    assert [n["title"] for n in notes] == ["Your budget account was locked"]
    assert client.post("/api/me/notices/seen", json={"ids": [notes[0]["id"]]}).status_code == 200
    assert client.get("/api/session").json()["user"]["notices"] == []


def test_a_password_change_is_noticed_and_viewers_can_dismiss(client):
    _add(client, "viewer", "viewer")
    assert _as(client, "viewer").status_code == 200
    assert client.post("/api/password", json={"current": PASSWORD, "new": NEW}).status_code == 200
    notes = client.get("/api/session").json()["user"]["notices"]
    assert notes and notes[0]["title"] == "Your budget password was changed"
    assert client.post("/api/me/notices/seen", json={"ids": [n["id"] for n in notes]}).status_code == 200


def test_nobody_can_dismiss_someone_elses_notices(client):
    _add(client)
    assert _as(client, "partner").status_code == 200
    client.post("/api/password", json={"current": PASSWORD, "new": NEW})
    theirs = client.get("/api/session").json()["user"]["notices"][0]["id"]
    assert _as(client, "admin").status_code == 200
    client.post("/api/me/notices/seen", json={"ids": [theirs]})
    assert _as(client, "partner", NEW).status_code == 200
    assert [n["id"] for n in client.get("/api/session").json()["user"]["notices"]] == [theirs]


def test_the_server_admin_hears_about_new_admins_in_the_app(client):
    uid = _add(client)
    client.put(f"/api/admin/users/{uid}/role", json={"role": "admin"})
    titles = [n["title"] for n in client.get("/api/session").json()["user"]["notices"]]
    assert "partner is now an admin of your budget server" in titles


def test_old_notices_are_trimmed(client):
    from app import audit
    conn = db.connect()
    try:
        uid = conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
        for n in range(audit.NOTICE_MAX + 10):
            audit.notify(conn, uid, f"t{n}", "b")
        assert conn.execute("SELECT COUNT(*) FROM notices WHERE user_id = ?", (uid,)).fetchone()[0] == audit.NOTICE_MAX
    finally:
        conn.close()
    assert len(client.get("/api/session").json()["user"]["notices"]) == 10   # the newest few at a time


@pytest.mark.parametrize("path", ["/api/admin/users/1/reset-link"])
def test_the_demo_blocks_reset_links(path):
    from app import demo
    assert demo.blocked(path)
