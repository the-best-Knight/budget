"""A reset link only goes to an address its owner proved is theirs. The reset screen is public, so if it
took an email, or used one nobody had confirmed, someone could point another person's link at themselves."""
import time

import pytest

from app import db
from conftest import PASSWORD, confirmed_email
from test_email import outbox  # noqa: F401  (the fixture)


def _token(msg, kind="confirm"):
    return msg.get_body(("plain",)).get_content().split(f"/?{kind}=")[1].split()[0]


def _add(client, email="me@example.test"):
    return client.put("/api/me/email", json={"email": email, "password": PASSWORD})


def _me(client):
    return client.get("/api/session").json()["user"]


def _resets(outbox):  # noqa: F811
    return [m["To"] for m in outbox if "/?reset=" in m.get_body(("plain",)).get_content()]


def test_an_address_works_only_after_its_link(client, outbox):  # noqa: F811
    r = _add(client).json()
    assert r == {"email": "me@example.test", "email_ok": False, "sent": True}
    [msg] = outbox
    assert msg["To"] == "me@example.test" and msg["Subject"] == "Confirm your email"
    assert "admin" not in msg.as_string()   # a mistyped address is a stranger's: don't tell them the username
    client.post("/api/password/forgot", json={"who": "admin"})
    assert _resets(outbox) == []
    assert client.post("/api/me/email/confirm", json={"token": _token(msg)}).json() == {"email": "me@example.test", "email_ok": True}
    assert _me(client)["email_ok"] is True
    client.post("/api/password/forgot", json={"who": "admin"})
    assert _resets(outbox) == ["me@example.test"]


def test_the_reset_screen_takes_a_username_and_never_an_email(client, outbox):  # noqa: F811
    confirmed_email(client); outbox.clear()
    said = {client.post("/api/password/forgot", json={"who": w}).json()["message"] for w in ("me@example.test", "thief@example.test", "nobody")}
    assert len(said) == 1 and outbox == []
    # extra fields don't pick where it goes
    r = client.post("/api/password/forgot", json={"who": "admin", "email": "thief@example.test"})
    assert _resets(outbox) in ([], ["me@example.test"]) and r.status_code in (200, 422)


def test_every_kind_of_account_gets_the_same_answer(client, outbox):  # noqa: F811
    answers = [client.post("/api/password/forgot", json={"who": "nobody"})]
    answers.append(client.post("/api/password/forgot", json={"who": "admin"}))   # no email
    _add(client)
    answers.append(client.post("/api/password/forgot", json={"who": "admin"}))   # not confirmed
    confirmed_email(client)
    answers.append(client.post("/api/password/forgot", json={"who": "admin"}))   # confirmed
    assert len({(a.status_code, a.text) for a in answers}) == 1


def test_a_changed_address_has_to_be_confirmed_again(client, outbox):  # noqa: F811
    _add(client)
    first = _token(outbox[0])
    client.post("/api/me/email/confirm", json={"token": first})
    outbox.clear()
    assert _add(client, "new@example.test").json()["email_ok"] is False
    assert sorted((m["To"], m["Subject"]) for m in outbox) == [("me@example.test", "Your budget email was changed"), ("new@example.test", "Confirm your email")]
    client.post("/api/password/forgot", json={"who": "admin"})
    assert _resets(outbox) == []
    assert client.post("/api/me/email/confirm", json={"token": first}).status_code == 400   # the old address's link
    assert _me(client)["email_ok"] is False


def test_the_link_needs_that_account_signed_in(client, outbox):  # noqa: F811
    _add(client)
    token = _token(outbox[0])
    assert client.post("/api/admin/users", json={"username": "pat", "password": "seven quiet lamps glow", "household": "Home"}).status_code == 201
    client.post("/api/logout", json={})
    assert client.post("/api/me/email/confirm", json={"token": token}).status_code == 401
    assert client.post("/api/login", json={"username": "pat", "password": "seven quiet lamps glow"}).status_code == 200
    assert client.post("/api/me/email/confirm", json={"token": token}).status_code == 400
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert _me(client)["email_ok"] is False


def test_links_expire_and_sending_has_a_limit(client, outbox, monkeypatch):  # noqa: F811
    _add(client)
    for _ in range(4):
        assert client.post("/api/me/email/resend", json={}).status_code == 200
    assert client.post("/api/me/email/resend", json={}).status_code == 429
    assert _add(client, "someone@example.test").status_code == 429 and _me(client)["email"] == "me@example.test"
    c = db.connect()
    with c:
        c.execute("UPDATE email_confirms SET sent_at = ?", (int(time.time()) - 25 * 3600,))
    c.close()
    assert client.post("/api/me/email/confirm", json={"token": _token(outbox[0])}).status_code == 400


def test_an_unconfirmed_address_gets_no_alerts(client, outbox):  # noqa: F811
    _add(client); outbox.clear()
    client.post("/api/password", json={"current": PASSWORD, "new": "another long password here"})
    assert outbox == []


@pytest.mark.parametrize("email, ok", [("me@example.test", 1), (None, 0)])
def test_addresses_from_before_the_upgrade_keep_working(client, email, ok):
    c = db.connect()
    c.execute("UPDATE users SET email = ?", (email,))
    c.commit()
    c.execute("ALTER TABLE users DROP COLUMN email_ok")
    c.execute("PRAGMA user_version = 29")
    db.migrate(c); c.commit()
    assert c.execute("SELECT email_ok FROM users").fetchone()[0] == ok
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    c.close()


def test_a_failed_send_is_reported_and_saves_nothing(client, outbox, monkeypatch):  # noqa: F811
    """People are held at the email step until it's confirmed, so a mail problem has to show."""
    from app import mail
    def broken(msg):
        raise OSError("mail server is down")
    monkeypatch.setattr(mail, "_deliver", broken)
    r = _add(client)
    assert r.status_code == 502 and "couldn't be sent" in r.json()["detail"]
    assert _me(client)["email"] == ""


def test_the_email_step_is_only_where_mail_works_and_never_for_the_server_admin():
    from pathlib import Path
    js = (Path(__file__).parent.parent / "app/static/js/13-login-and-start.js").read_text()
    gate = js.split("function needsEmail()")[1].split("}")[0]
    for part in ("SESSION.email_reset", "!u.email_ok", "!u.server_admin", "!EMAIL_SKIP"):
        assert part in gate
