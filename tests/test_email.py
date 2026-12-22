import pytest

from app import main, mail
from conftest import PASSWORD


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "budget@example.test")
    monkeypatch.setenv("APP_URL", "https://budget.example.test")
    monkeypatch.setattr(mail, "_deliver", lambda msg: sent.append(msg))
    monkeypatch.setattr(mail.threading, "Thread", lambda target, daemon: type("T", (), {"start": staticmethod(target)})())
    return sent


def _link(msg):
    body = msg.get_body(("plain",)).get_content()
    return body.split("/?reset=")[1].split()[0]


def test_no_email_set_up_means_no_reset(client):
    assert client.get("/api/session").json()["email_reset"] is False
    assert client.post("/api/password/forgot", json={"who": "admin"}).status_code == 503


def test_reset_by_email_end_to_end(client, outbox):
    assert client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD}).status_code == 200
    client.post("/api/logout", json={})
    assert client.get("/api/session").json()["email_reset"] is True
    r = client.post("/api/password/forgot", json={"who": "admin"})
    assert r.status_code == 200 and len(outbox) == 1
    msg = outbox[0]
    assert msg["To"] == "me@example.test" and "https://budget.example.test/?reset=" in msg.get_body(("plain",)).get_content()
    token = _link(msg)
    assert client.post("/api/password/reset", json={"token": token, "password": "a brand new password"}).status_code == 200
    assert client.post("/api/password/reset", json={"token": token, "password": "another new password"}).status_code == 400   # used once
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 401
    assert client.post("/api/login", json={"username": "admin", "password": "a brand new password"}).status_code == 200
    assert any("password was changed" in m["Subject"] for m in outbox)


def test_unknown_accounts_get_the_same_answer(client, outbox):
    a = client.post("/api/password/forgot", json={"who": "nobody"}).json()
    b = client.post("/api/password/forgot", json={"who": "admin"}).json()   # exists, but no email yet
    assert a == b and outbox == []


def test_reset_links_expire(client, outbox, monkeypatch):
    client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD})
    client.post("/api/password/forgot", json={"who": "me@example.test"})
    token = _link(outbox[0])
    real = main.time.time
    monkeypatch.setattr(main.time, "time", lambda: real() + 31 * 60)
    assert client.post("/api/password/reset", json={"token": token, "password": "a brand new password"}).status_code == 400


def test_lockout_sends_an_alert(client, outbox):
    client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD})
    client.post("/api/logout", json={})
    for _ in range(5):
        client.post("/api/login", json={"username": "admin", "password": "wrong password!"})
    assert any("locked" in m["Subject"] for m in outbox)


def test_bad_email_is_refused(client):
    assert client.put("/api/me/email", json={"email": "not an email", "password": PASSWORD}).status_code == 422


def test_admin_sets_up_email_in_the_app(client, monkeypatch):
    sent = []
    monkeypatch.setattr(mail, "_deliver", lambda msg: sent.append(msg))
    body = {"provider": "gmail", "address": "budget.app@gmail.com", "password": "abcd efgh ijkl mnop", "app_url": "https://budget.example.test/"}
    r = client.put("/api/admin/email", json=body)
    assert r.status_code == 200 and sent and sent[0]["To"] == "budget.app@gmail.com"
    s = client.get("/api/admin/email").json()
    assert s["enabled"] and s["source"] == "app" and s["provider"] == "gmail" and s["app_url"] == "https://budget.example.test"
    assert "password" not in s and "abcd" not in str(s)   # the password never comes back
    assert client.get("/api/session").json()["email_reset"] is True
    assert client.delete("/api/admin/email", headers={"Content-Type": "application/json"}).status_code == 200
    assert client.get("/api/admin/email").json()["enabled"] is False


def test_settings_that_fail_the_test_are_not_saved(client, monkeypatch):
    def refuse(msg):
        raise OSError("auth failed")
    monkeypatch.setattr(mail, "_deliver", refuse)
    r = client.put("/api/admin/email", json={"provider": "icloud", "address": "me@icloud.com", "password": "wrong"})
    assert r.status_code == 502 and "didn't go through" in r.json()["detail"]
    assert client.get("/api/admin/email").json()["enabled"] is False


def test_env_settings_win_and_lock_the_form(client, outbox):
    assert client.get("/api/admin/email").json()["source"] == "env"
    assert client.put("/api/admin/email", json={"provider": "gmail", "address": "x@gmail.com", "password": "p"}).status_code == 409


# Resend signs in as "resend" while the mail comes from your own address.
def test_other_can_sign_in_with_a_username_and_still_send_from_the_address(client, monkeypatch):
    seen = {}

    class Server:
        def __init__(self, host, port, timeout): seen["host"] = host
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self, context): pass
        def login(self, user, password): seen["user"] = user
        def send_message(self, msg): seen["from"] = msg["From"]

    monkeypatch.setattr(mail.smtplib, "SMTP", Server)
    body = {"provider": "other", "address": "budget@example.com", "password": "key", "host": "smtp.example.com", "username": " resend "}
    assert client.put("/api/admin/email", json=body).status_code == 200
    assert seen["user"] == "resend" and "budget@example.com" in seen["from"]
    s = client.get("/api/admin/email").json()
    assert s["username"] == "resend" and s["address"] == "budget@example.com"
    # blank signs in with the address, as before
    assert client.put("/api/admin/email", json={**body, "username": ""}).status_code == 200
    assert seen["user"] == "budget@example.com" and client.get("/api/admin/email").json()["username"] == ""
    # Gmail and the others always use the address
    assert client.put("/api/admin/email", json={"provider": "gmail", "address": "me@gmail.com", "password": "p", "username": "x"}).status_code == 200
    assert seen["user"] == "me@gmail.com"


# Ian, on the first test email: "it doesn't look professional: the sender shows as plain 'budget' and it's one line of plain text".
def test_emails_have_a_sender_name_and_both_versions(client, outbox):
    client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD})
    outbox.clear()
    client.post("/api/logout", json={})
    client.post("/api/password/forgot", json={"who": "admin"})
    msg = outbox[-1]
    assert msg["From"] == "Budget App <budget@example.test>" and msg["Date"] and msg["Message-ID"].endswith("@example.test>")
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]   # the last one is the one mail apps prefer
    plain, page = msg.get_body(("plain",)).get_content(), msg.get_body(("html",)).get_content()
    link = "https://budget.example.test/?reset=" + _link(msg)
    assert f"Choose a new password:\n{link}" in plain and page.count('href="' + link + '"') == 2   # the button, and the link under it
    for text in ("Reset your budget password", "ignore this email", "You got this because"):
        assert text in page
    assert "prefers-color-scheme:dark" in page and "<img" not in page and "url(" not in page and "<link" not in page and "src=" not in page


def test_email_text_is_escaped(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "Our money <me@example.test>")
    msg = mail.build("you@example.test", "A passkey was added", 'A passkey (<img src="x">) was added.\n\nSecond part.', action=("Go", 'https://a.test/?a=1&b="2"'))
    page = msg.get_body(("html",)).get_content()
    assert "<img" not in page and "&lt;img src=&quot;x&quot;&gt;" in page and 'a=1&amp;b=&quot;2&quot;"' in page
    assert msg["From"] == "Our money <me@example.test>"   # a name they chose themselves stays


def test_the_test_button_sends_the_same_look(client, outbox):
    client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD})
    outbox.clear()
    assert client.post("/api/admin/email/test", json={}).status_code == 200
    page = outbox[-1].get_body(("html",)).get_content()
    assert "Email is set up and working." in page and 'href="https://budget.example.test"' in page and "asked for a test email" in page
