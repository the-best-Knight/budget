"""NIST SP 800-63B-4 passwords: 15+ characters alone, 8+ with a second factor, at most 256,
no character-type rules, no common or leaked passwords, and a one-time ask to people whose
old password falls short."""
import pytest
from fastapi import HTTPException

from app import auth, db
from conftest import PASSWORD

LONG_WORDS = "maple river quiet lamp"   # lowercase words only: no composition rules


def _setup(anon, password):
    return anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Home", "username": "admin", "password": password})


def test_fifteen_characters_with_a_password_alone(anon):
    assert len("lantern quietl") == 14 and _setup(anon, "lantern quietl").status_code == 422
    r = _setup(anon, "x" * 14)
    assert r.status_code == 422 and "15 characters" in r.json()["detail"]
    assert _setup(anon, LONG_WORDS).status_code == 200


def test_at_most_256(anon):
    assert _setup(anon, ("plum tree " * 30)[:257]).status_code == 422


def test_common_and_leaked_passwords_are_refused():
    common = next(p for p in auth._common() if len(p) >= 15)
    assert "common or leaked" in auth.password_problem(common.upper())   # case doesn't help
    assert "common or leaked" in auth.password_problem("z" * 20)
    assert auth.password_problem(LONG_WORDS) is None


def test_username_cant_be_in_it(anon):
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Home", "username": "rosalind",
                                      "password": "rosalind keeps the books"})
    assert r.status_code == 422 and "username" in r.json()["detail"]


def test_eight_is_enough_with_two_step(client):
    r = client.post("/api/password", json={"current": PASSWORD, "new": "nine char"})
    assert r.status_code == 422 and "15" in r.json()["detail"]
    c = db.connect(); c.execute("UPDATE users SET totp_on = 1 WHERE username = 'admin'"); c.commit(); c.close()
    assert client.get("/api/session").json()["user"]["pw_min"] == 8
    assert client.post("/api/password", json={"current": PASSWORD, "new": "nine char"}).status_code == 200


def test_the_rules_hold_without_a_user_too():
    with pytest.raises(HTTPException):
        auth.check_new_password("short one")
    auth.check_new_password(LONG_WORDS)


def test_an_old_short_password_is_asked_about_once(client):
    c = db.connect()
    c.execute("UPDATE users SET password_hash = ? WHERE username = 'admin'", (auth.hash_password("tenletters"),)); c.commit(); c.close()
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": "admin", "password": "tenletters"}).status_code == 200
    assert client.get("/api/session").json()["user"]["pw_upgrade"] is True
    assert client.post("/api/me/pw-upgrade/later", json={}).status_code == 200
    assert client.get("/api/session").json()["user"]["pw_upgrade"] is False
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "admin", "password": "tenletters"})
    assert client.get("/api/session").json()["user"]["pw_upgrade"] is False   # only once


def test_a_good_password_is_never_asked_about(client):
    assert client.get("/api/session").json()["user"]["pw_upgrade"] is False


def test_changing_the_password_clears_the_ask(client):
    c = db.connect(); c.execute("UPDATE users SET pw_upgrade = 1 WHERE username = 'admin'"); c.commit(); c.close()
    assert client.post("/api/password", json={"current": PASSWORD, "new": LONG_WORDS}).status_code == 200
    assert client.get("/api/session").json()["user"]["pw_upgrade"] is False
