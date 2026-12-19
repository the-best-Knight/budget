"""Asking for a reset link must not clear a sign-in lock. Anyone can ask for one, so before this fix
someone guessing passwords could ask for a link every 4 tries and never get locked out."""
import pytest

from app import auth, mail
from conftest import PASSWORD


@pytest.fixture
def email_on(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "budget@example.test")
    monkeypatch.setenv("APP_URL", "https://budget.example.test")
    monkeypatch.setattr(mail, "_deliver", lambda msg: None)
    monkeypatch.setattr(mail.threading, "Thread", lambda target, daemon: type("T", (), {"start": staticmethod(target)})())


def _wrong(client, times):
    for _ in range(times):
        assert client.post("/api/login", json={"username": "admin", "password": "wrong password"}).status_code == 401


def test_reset_link_request_does_not_clear_the_count(client, email_on):
    assert client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD}).status_code == 200
    client.post("/api/logout", json={})
    _wrong(client, auth.MAX_FAILURES - 1)
    assert client.post("/api/password/forgot", json={"who": "admin"}).status_code == 200
    _wrong(client, 1)
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.status_code == 429                                   # still locked


def test_good_sign_in_still_clears_the_count(client):
    client.post("/api/logout", json={})
    _wrong(client, auth.MAX_FAILURES - 1)
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
    client.post("/api/logout", json={})
    _wrong(client, auth.MAX_FAILURES - 1)
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
