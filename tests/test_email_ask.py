"""The server's admin is offered email setup once after the first account, then at every invite
until password resets by email work. Never while they work, and never to anyone else."""
from app import auth, mail
from conftest import PASSWORD


def _ask(client):
    return client.get("/api/session").json()["user"]["email_ask"]


def test_offered_after_setup_then_at_every_invite(client):
    assert _ask(client) == "first"
    assert client.post("/api/admin/email/later", json={}).json() == {"email_ask": "invite"}
    assert _ask(client) == "invite"
    assert client.post("/api/admin/email/later", json={}).json() == {"email_ask": "invite"}   # keeps asking
    assert _ask(client) == "invite"


def test_not_offered_once_email_is_set_up(client, monkeypatch):
    monkeypatch.setattr(mail, "_deliver", lambda msg: None)
    r = client.put("/api/admin/email", json={"provider": "gmail", "address": "budget.app@gmail.com", "password": "abcdefghijklmnop",
                                             "app_url": "https://budget.example.com"})
    assert r.status_code == 200
    assert _ask(client) is None
    assert client.delete("/api/admin/email", headers={"Content-Type": "application/json"}).status_code == 200
    assert _ask(client) == "invite"   # resets don't work again: asked at the next invite


def test_still_offered_when_email_is_on_but_resets_have_no_app_address(client, monkeypatch):
    monkeypatch.setattr(mail, "_deliver", lambda msg: None)
    r = client.put("/api/admin/email", json={"provider": "gmail", "address": "budget.app@gmail.com", "password": "abcdefghijklmnop"})
    assert r.status_code == 200
    assert client.get("/api/session").json()["email_reset"] is False
    assert _ask(client) == "invite"


def test_not_offered_when_email_comes_from_the_env_file(client, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "budget@example.test")
    assert _ask(client) is None


def test_only_the_servers_admin_is_offered(client):
    token = client.post("/api/admin/invites", json={"where": "new"}).json()["token"]
    client.post("/api/logout", json={})
    assert client.post("/api/invite/accept", json={"token": token, "username": "pat", "password": PASSWORD, "household": "Pat's"}).status_code == 200
    assert _ask(client) is None
    assert client.post("/api/admin/email/later", json={}).status_code == 403
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert _ask(client) == "first"   # pat's visit changed nothing for the admin


def test_not_offered_with_cloudflare_access(client, monkeypatch):
    monkeypatch.setattr(auth, "MODE", "cloudflare")
    from app.core import email_ask
    from app import db
    conn = db.connect()
    u = conn.execute("SELECT * FROM users WHERE username = 'admin'").fetchone()
    assert email_ask(conn, u) is None
    conn.close()


def test_email_setup_screen_explains_itself():
    """Plain numbered steps with links to the right page, and a How does this work? card.
    Links open in a new tab without handing this page to the mail provider."""
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "app/static/js/10-settings-and-people.js").read_text()
    assert "How does this work?" in js
    for page in ("myaccount.google.com/apppasswords", "account.apple.com", "login.yahoo.com/account/security"):
        assert page in js
    assert "rel: 'noopener noreferrer'" in js
    assert "not your Gmail password" in js
