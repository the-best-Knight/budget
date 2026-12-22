import os
import pytest
from fastapi.testclient import TestClient

from app import auth, db, main

PASSWORD = "correct horse battery"


@pytest.fixture
def conn(tmp_path):
    c = db.init(str(tmp_path / "t.db"))
    yield c
    c.close()


@pytest.fixture
def anon(tmp_path, monkeypatch):
    """A fresh app with no users yet, nobody logged in."""
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.setattr(main, "BACKUP_DIR", "")
    monkeypatch.setattr(auth, "MODE", "password")
    monkeypatch.setattr(auth, "TEAM", "")
    monkeypatch.setattr(auth, "AUD", "")
    if os.environ.get("TEST_ENCRYPTED"):   # run the whole suite against an encrypted database
        monkeypatch.setattr(db, "_KEY", None)
        db.load_key(str(tmp_path / "budget.key"))
    monkeypatch.setattr(auth, "_tickets", {})
    with TestClient(main.app, base_url="http://localhost") as c:
        yield c


@pytest.fixture
def client(anon):
    """Set up through the first-run screen and logged in as "admin"."""
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Home", "username": "admin", "password": PASSWORD})
    assert r.status_code == 200, r.text
    # New households start nearly empty. Most tests want the usual cards, savings and categories.
    r = anon.post("/api/guide/setup", json={"accounts": STARTER_ACCOUNTS, "categories": STARTER_CATS})
    assert r.status_code == 200, r.text
    # Most tests are about accounts that have been in use a while, so purchases dated earlier
    # this month count toward their balances. test_guide covers a card set up today.
    c = db.connect()
    with c:
        c.execute("UPDATE accounts SET balance_from = NULL")
    c.close()
    return anon


STARTER_ACCOUNTS = [{"name": "Credit card", "kind": "credit"}, {"name": "Cash", "kind": "cash"},
                    {"name": "Emergency fund", "kind": "emergency"}, {"name": "High-yield savings", "kind": "hysa"}]
STARTER_CATS = ["Groceries & Food", "Shopping & Household", "Fuel", "Dining Out", "Pets", "Other"]


def confirmed_email(client, address="me@example.test"):
    """Add an email as whoever is signed in and mark it confirmed, without going through the link."""
    r = client.put("/api/me/email", json={"email": address, "password": PASSWORD})
    assert r.status_code == 200, r.text
    c = db.connect()
    with c:
        c.execute("UPDATE users SET email_ok = 1 WHERE email = ?", (address,))
    c.close()
