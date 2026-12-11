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
    body = msg.get_content()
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
    assert msg["To"] == "me@example.test" and "https://budget.example.test/?reset=" in msg.get_content()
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
