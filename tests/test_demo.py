"""Demo mode: every visitor gets their own sample budget, the risky features are turned off,
and it never runs on a database with real accounts."""
import os
import time

import pytest
from fastapi.testclient import TestClient

from app import auth, db, demo, main


@pytest.fixture
def demo_app(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "demo.db"))
    monkeypatch.setattr(main, "BACKUP_DIR", "")
    monkeypatch.setattr(auth, "MODE", "password")
    monkeypatch.setattr(demo, "ON", True)
    if os.environ.get("TEST_ENCRYPTED"):
        monkeypatch.setattr(db, "_KEY", None)
        db.load_key(str(tmp_path / "budget.key"))
    with TestClient(main.app, base_url="http://localhost") as c:
        yield c


def _visitor(app):
    c = TestClient(main.app, base_url="http://localhost")
    r = c.get("/api/session")
    assert r.status_code == 200, r.text
    return c, r.json()


def test_a_visitor_is_signed_in_to_a_sample_budget(demo_app):
    s = demo_app.get("/api/session").json()
    assert s["demo"] is True and s["user"] and s["user"]["username"].startswith("demo-")
    assert s["user"]["is_admin"] is False   # the page would ask for the admin list, which is off
    st = demo_app.get("/api/state").json()
    assert len(st["transactions"]) > 20
    assert [i["name"] for i in st["incomes"]] == ["Paycheck"]
    assert {b["name"] for b in st["bills"]} >= {"Rent", "Electric"}
    assert {x["name"] for x in st["subscriptions"]} >= {"Streaming", "Gym"}
    assert st["settings"]["onboarded"] == 1
    # the same browser keeps the same copy
    assert demo_app.get("/api/session").json()["user"]["username"] == s["user"]["username"]


def test_visitors_never_see_each_others_changes(demo_app):
    a, sa = _visitor(demo_app)
    b, sb = _visitor(demo_app)
    assert sa["user"]["username"] != sb["user"]["username"]
    acct = a.get("/api/state").json()["accounts"][0]["id"]
    r = a.post("/api/transactions", json={"account_id": acct, "date": time.strftime("%Y-%m-%d"), "description": "Only in A", "amount": 1234})
    assert r.status_code in (200, 201), r.text
    assert any(t["description"] == "Only in A" for t in a.get("/api/state").json()["transactions"])
    assert not any(t["description"] == "Only in A" for t in b.get("/api/state").json()["transactions"])


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/login/code"), ("POST", "/api/setup"), ("POST", "/api/password"), ("POST", "/api/password/forgot"),
    ("POST", "/api/password/reset"), ("GET", "/api/admin/users"), ("PUT", "/api/admin/email"), ("POST", "/api/admin/invites"),
    ("GET", "/api/invite"), ("POST", "/api/invite/accept"), ("PUT", "/api/me/email"), ("POST", "/api/me/two-step/start"),
    ("GET", "/api/me/passkeys"), ("POST", "/api/passkey/start"), ("POST", "/api/me/delete"), ("GET", "/api/me/signins"),
    ("POST", "/api/me/sign-out-others"), ("GET", "/api/export"), ("POST", "/api/import"), ("POST", "/api/admin/delete-household"),
])
def test_turned_off_in_the_demo(demo_app, method, path):
    demo_app.get("/api/session")
    r = demo_app.request(method, path, json={})
    assert r.status_code == 403 and "demo" in r.json()["detail"]


def test_the_rest_still_works(demo_app):
    demo_app.get("/api/session")
    for path in ("/api/state", "/api/reports", "/api/search?q=kroger"):
        assert demo_app.get(path).status_code == 200, path
    assert not demo.blocked("/api/state") and not demo.blocked("/api/transactions/1")


def test_old_copies_are_deleted(demo_app):
    a, sa = _visitor(demo_app)
    conn = db.connect()
    hh = conn.execute("SELECT household_id FROM users WHERE username = ?", (sa["user"]["username"],)).fetchone()[0]
    conn.execute("UPDATE demo_visitors SET created_at = ? WHERE household_id = ?", (int(time.time()) - demo.KEEP_SECONDS - 5, hh))
    conn.commit()
    conn.close()
    v, sv = _visitor(demo_app)   # a new visitor runs the cleanup
    assert sv["user"]["username"] != sa["user"]["username"]
    conn = db.connect()
    # the old visitor's login and data are gone (SQLite may hand the freed id to the new visitor)
    assert conn.execute("SELECT COUNT(*) FROM users WHERE username = ?", (sa["user"]["username"],)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM households WHERE name = ?", (sa["user"]["household"],)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM households").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(DISTINCT household_id) FROM transactions").fetchone()[0] == 1
    conn.close()


def test_the_cap_removes_the_oldest(demo_app, monkeypatch):
    monkeypatch.setattr(demo, "MAX_COPIES", 2)
    for _ in range(4):
        _visitor(demo_app)
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM demo_visitors").fetchone()[0] <= 2
    conn.close()


def test_one_address_cannot_make_endless_copies(demo_app, monkeypatch):
    monkeypatch.setattr(demo, "PER_IP_HOUR", 2)
    codes = [TestClient(main.app, base_url="http://localhost").get("/api/session").status_code for _ in range(4)]
    assert codes[-1] == 429


def test_refuses_a_database_with_real_accounts(tmp_path):
    c = db.init(str(tmp_path / "real.db"))
    db.add_user(c, "ian", "Home", auth.hash_password("correct horse battery"), is_admin=True)
    with pytest.raises(RuntimeError, match="real accounts"):
        demo.check_database(c)
    c.close()


def test_no_backups_and_the_page_says_demo():
    from pathlib import Path
    root = Path(__file__).parent.parent / "app"
    assert 'BACKUP_DIR = "" if demo.ON else' in (root / "main.py").read_text()
    assert 'id="demoNote"' in (root / "static" / "index.html").read_text()
    assert "$('demoNote').hidden = !sess.demo;" in (root / "static" / "js" / "13-login-and-start.js").read_text()


def test_normal_mode_is_unchanged(client):
    s = client.get("/api/session").json()
    assert "demo" not in s and s["user"]["username"] == "admin"
    assert client.get("/api/admin/users").status_code == 200


def test_demo_login_is_off_without_a_demo_password(demo_app):
    r = demo_app.post("/api/login", json={"username": "user", "password": "anything"})
    assert r.status_code == 403 and "demo" in r.json()["detail"]


@pytest.fixture
def locked_demo(demo_app, monkeypatch):
    monkeypatch.setattr(demo, "PASSWORD", "test-demo-pass!!")
    monkeypatch.setattr(demo, "USER", "user")
    return demo_app


def test_with_a_demo_password_visitors_sign_in_first(locked_demo):
    s = locked_demo.get("/api/session").json()
    assert s["demo"] is True and s["user"] is None and s["mode"] == "demo"
    assert locked_demo.get("/api/state").status_code == 401
    r = locked_demo.post("/api/login", json={"username": "User ", "password": "test-demo-pass!!"})
    assert r.status_code == 200, r.text
    s = locked_demo.get("/api/session").json()
    assert s["user"]["username"].startswith("demo-") and not s["user"]["is_admin"]
    assert locked_demo.get("/api/state").json()["transactions"]


def test_each_demo_sign_in_gets_its_own_copy(locked_demo):
    a = TestClient(main.app, base_url="http://localhost")
    b = TestClient(main.app, base_url="http://localhost")
    for c in (a, b):
        assert c.post("/api/login", json={"username": "user", "password": "test-demo-pass!!"}).status_code == 200
    assert a.get("/api/session").json()["user"]["username"] != b.get("/api/session").json()["user"]["username"]


def test_wrong_demo_passwords_are_refused_then_slowed(locked_demo):
    for bad in ({"username": "user", "password": "nope"}, {"username": "admin", "password": "test-demo-pass!!"},
                {"username": "user", "password": ""}):
        assert locked_demo.post("/api/login", json=bad).status_code == 401
    for _ in range(auth.IP_MAX):
        locked_demo.post("/api/login", json={"username": "user", "password": "guess"})
    r = locked_demo.post("/api/login", json={"username": "user", "password": "test-demo-pass!!"})
    assert r.status_code == 429   # this device has to wait, even with the right password
    assert locked_demo.get("/api/session").json()["user"] is None


def test_a_new_demo_copy_opens_with_the_welcome_and_tour(demo_app):
    s = demo_app.get("/api/session").json()
    assert s["user"]["prefs"]["welcomed"] is False   # the page shows the thank-you note, then the tour
    page = demo_app.get("/").text
    for part in ('id="tour"', 'id="tour-next"', 'id="tour-back"', 'id="tour-skip"', 'id="demoTour"'):
        assert part in page
    js = demo_app.get("/static/app.js").text
    assert "Thanks for checking out my app" in js and "function tourStart" in js
