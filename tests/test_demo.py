"""Demo mode: every visitor gets their own sample budget, the risky features are turned off,
and it never runs on a database with real accounts."""
import os
import time
from datetime import date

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
    ("POST", "/api/me/sign-out-others"), ("GET", "/api/export"), ("POST", "/api/admin/delete-household"),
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
    js = (root / "static" / "js" / "13-login-and-start.js").read_text() + (root / "static" / "js" / "12-new-month-and-guide.js").read_text()
    assert "$('demoNote').hidden = !(sess.demo && !sess.user);" in js   # on the sign-in page
    assert "toast('Demo with sample data. Changes reset.'" in js         # inside, once per sign-in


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


# ---------- one visitor can't spoil the demo for everyone ----------
def _hh_rows(username, table="transactions"):
    conn = db.connect()
    try:
        hh = conn.execute("SELECT household_id FROM users WHERE username = ?", (username,)).fetchone()[0]
        return hh, conn.execute(f"SELECT COUNT(*) FROM {table} WHERE household_id = ?", (hh,)).fetchone()[0]   # nosec B608
    finally:
        conn.close()


def _buy(c, acct, n):
    return c.post("/api/transactions", json={"date": "2026-11-10", "description": f"Shop {n}", "amount": 100 + n, "account_id": acct})


def test_a_demo_copy_stops_growing_at_its_cap(demo_app, monkeypatch):
    monkeypatch.setattr(demo, "WRITES_PER_MIN", 10_000)
    a, sa = _visitor(demo_app)
    b, sb = _visitor(demo_app)
    month = date.today().strftime("%Y-%m")
    assert a.post(f"/api/months/{month}/subscription-charges", json={}).status_code == 200   # as the page does before loading
    acct = a.get("/api/state").json()["accounts"][0]["id"]
    hh, have = _hh_rows(sa["user"]["username"])
    conn = db.connect()
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
              if "household_id" in [c[1] for c in conn.execute(f'PRAGMA table_info("{r[0]}")')] and r[0] != "demo_visitors"]
    biggest = max(conn.execute(f'SELECT COUNT(*) FROM "{t}" WHERE household_id = ?', (hh,)).fetchone()[0] for t in tables)   # nosec B608
    conn.close()
    assert biggest == have   # purchases are the biggest table in a fresh copy
    monkeypatch.setattr(demo, "MAX_ROWS", have + 3)
    conn = db.connect()
    demo.cap_rows(conn)
    conn.close()
    rs = [_buy(a, acct, i) for i in range(6)]; codes = [r.status_code for r in rs]
    assert codes[:3] == [201, 201, 201] and set(codes[3:]) == {403}
    r = _buy(a, acct, 99)
    assert r.json()["detail"] == demo.FULL
    assert _hh_rows(sa["user"]["username"])[1] == have + 3
    # someone else's copy is untouched and still has room for its own changes
    bacct = b.get("/api/state").json()["accounts"][0]["id"]
    assert b.delete(f"/api/transactions/{b.get('/api/state').json()['transactions'][0]['id']}",
                    headers={"Content-Type": "application/json"}).status_code == 200
    assert _buy(b, bacct, 1).status_code == 201


def test_too_many_changes_a_minute_are_slowed(demo_app, monkeypatch):
    monkeypatch.setattr(demo, "WRITES_PER_MIN", 3)
    monkeypatch.setattr(demo, "_writes", {})
    a, _ = _visitor(demo_app)
    acct = a.get("/api/state").json()["accounts"][0]["id"]
    codes = [_buy(a, acct, i).status_code for i in range(4)]
    assert codes == [201, 201, 201, 429]
    assert a.get("/api/state").status_code == 200   # reading still works
    # it's per address, and it wears off after a minute
    assert not demo.too_fast("203.0.113.9")
    assert not demo.too_fast("testclient", now=10**9)


def test_demo_requests_are_small(demo_app):
    a, _ = _visitor(demo_app)
    r = a.put("/api/me/prefs", content=b'{"name":"' + b"x" * (demo.MAX_BODY + 10) + b'"}',
              headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_visitor_text_is_never_turned_into_page_code():
    """Copies are private, but check anyway: the page only ever sets text, and the CSP allows no inline script."""
    import glob
    js = "".join(open(p).read() for p in sorted(glob.glob("app/static/js/*.js")))
    for sink in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert sink not in js, sink
    assert "script-src 'self'" in main.CSP and "unsafe-inline" not in main.CSP


def test_the_demo_can_sign_out(locked_demo):
    assert locked_demo.get("/api/session").json()["demo_login"] is True
    assert locked_demo.post("/api/login", json={"username": "user", "password": "test-demo-pass!!"}).status_code == 200
    assert locked_demo.get("/api/session").json()["user"]
    assert locked_demo.post("/api/logout", json={}).status_code == 200
    s = locked_demo.get("/api/session").json()
    assert s["user"] is None and s["demo_login"] is True   # back to the demo sign-in page
    page = locked_demo.get("/").text
    assert 'role="menuitem" id="demoTour"' in page and 'id="logoutBtn"' in page


def test_without_a_demo_password_there_is_no_sign_out(demo_app):
    assert demo_app.get("/api/session").json()["demo_login"] is False


def test_a_visitor_can_try_import_with_the_sample_bank_file(demo_app):
    demo_app.get("/api/session")   # becomes a visitor with their own copy
    st = demo_app.get("/api/state").json()
    acct = next(a["id"] for a in st["accounts"] if a["kind"] == "credit")
    p = demo_app.post("/api/import/preview", json={"account_id": acct, "sample": True})
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["logged"] >= 1 and p["maybe"] >= 1 and p["missing"] == 3
    assert any((r["match"] or {}).get("close") for r in p["rows"])   # a tip: same store, amount a little off
    r = demo_app.post("/api/import", json={"account_id": acct, "sample": True}).json()
    assert r["added"] == 3   # only the missing ones; nothing logged is doubled
    again = demo_app.post("/api/import/preview", json={"account_id": acct, "sample": True}).json()
    assert again["missing"] == 0


def test_the_sample_bank_file_is_the_same_the_second_time(tmp_path):
    """For any visitor: it used to be rebuilt from what was left, and now and then a row went missing."""
    from app import db, demo, importer
    conn = db.init(str(tmp_path / "demo.db"))
    demo.check_database(conn)

    def look(hh, acct):
        text = demo.sample_bank_csv(conn, hh, acct)
        table = importer.read_table(text)
        start, cols, _ = importer.locate(table)
        rows, errors = importer.read_rows(table, start, cols, True)
        assert not errors
        return text, rows, importer.match(conn, hh, acct, rows, importer.already_have(conn, hh, acct, rows))

    for _ in range(60):
        uid = demo.new_visitor(conn, db, {})
        hh = conn.execute("SELECT household_id FROM users WHERE id = ?", (uid,)).fetchone()[0]
        acct = conn.execute("SELECT id FROM accounts WHERE household_id = ? AND kind = 'credit' ORDER BY position", (hh,)).fetchone()[0]
        first, rows, found = look(hh, acct)
        missing = {n for n, (status, _) in enumerate(found) if status == "missing"}
        assert len(missing) == 3
        importer.mark_matched(conn, hh, acct, rows, found)
        import_id = conn.execute("INSERT INTO imports (household_id, account_id) VALUES (?,?)", (hh, acct)).lastrowid
        importer.store(conn, hh, acct, rows, import_id, missing)
        second, _, found = look(hh, acct)
        assert second == first
        assert "missing" not in [status for status, _ in found]
    conn.close()
