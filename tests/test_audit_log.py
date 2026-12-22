"""The security log: account and server changes that worked, readable by the server's admin,
emails when someone becomes an admin or a backup fails, and never anything that was typed."""
from app import audit, db, mail
from conftest import PASSWORD

H = {"Content-Type": "application/json"}


def _events(client):
    return [e["event"] for e in client.get("/api/admin/security-log").json()["events"]]


def _sent(monkeypatch):
    out = []
    monkeypatch.setattr(mail, "send", lambda to, subject, body, wait=False, **parts: out.append((to, subject, body)) or True)
    return out


def test_changes_that_worked_are_logged_with_who_did_them(client):
    assert client.post("/api/password", json={"current": PASSWORD, "new": PASSWORD + " two"}).status_code == 200
    assert client.post("/api/password", json={"current": "wrong", "new": PASSWORD + " three"}).status_code == 403
    events = client.get("/api/admin/security-log").json()["events"]
    changed = [e for e in events if e["event"] == "Changed their password"]
    assert len(changed) == 1 and changed[0]["actor"] == "admin"   # the failed try isn't a change


def test_someone_becoming_an_admin_is_logged_and_emailed(client, monkeypatch):
    sent = _sent(monkeypatch)
    c = db.connect(); c.execute("UPDATE users SET email = 'owner@example.com', email_ok = 1 WHERE username = 'admin'"); c.commit(); c.close()
    token = client.post("/api/admin/invites", json={"where": "mine", "role": "editor"}).json()["token"]
    other = client.__class__(client.app, base_url="http://localhost")
    assert other.post("/api/invite/accept", json={"token": token, "username": "pat", "password": PASSWORD}).status_code == 200
    pat = db.connect().execute("SELECT id FROM users WHERE username = 'pat'").fetchone()[0]
    assert client.put(f"/api/admin/users/{pat}/role", json={"role": "admin"}).status_code == 200
    events = _events(client)
    assert "Changed pat's access" in events and "pat became an admin" in events
    assert any(to == "owner@example.com" and "pat is now an admin" in subject for to, subject, _ in sent)


def test_a_new_household_owner_counts_as_a_new_admin(client, monkeypatch):
    _sent(monkeypatch)
    token = client.post("/api/admin/invites", json={"where": "new"}).json()["token"]
    other = client.__class__(client.app, base_url="http://localhost")
    other.post("/api/invite/accept", json={"token": token, "username": "sam", "password": PASSWORD, "household": "Sam's"})
    assert "sam became an admin" in _events(client)


def test_lockouts_are_logged(client):
    client.post("/api/logout", json={})
    for _ in range(12):
        if client.post("/api/login", json={"username": "admin", "password": "nope nope nope"}).status_code == 429:
            break
    c = db.connect()
    assert "Locked after too many wrong passwords" in [r[0] for r in c.execute("SELECT event FROM security_events")]
    c.close()


def test_only_the_server_admin_reads_it(client):
    token = client.post("/api/admin/invites", json={"where": "new"}).json()["token"]
    client.post("/api/logout", json={})
    client.post("/api/invite/accept", json={"token": token, "username": "pat", "password": PASSWORD, "household": "Pat's"})
    assert client.get("/api/admin/security-log").status_code == 403


def test_a_failed_backup_is_logged_and_emailed(client, monkeypatch):
    sent = _sent(monkeypatch)
    c = db.connect(); c.execute("UPDATE users SET email = 'owner@example.com', email_ok = 1 WHERE username = 'admin'"); c.commit(); c.close()
    audit.backup_failed(OSError("No space left on device: /backups/secret-path"))
    assert "The daily backup failed (OSError)" in _events(client)
    assert sent and sent[0][1] == "Your budget backup failed" and "secret-path" not in sent[0][2]


def test_nothing_typed_is_ever_logged(client, monkeypatch, capsys):
    monkeypatch.setattr(mail, "_deliver", lambda msg: None)
    secrets = [PASSWORD, PASSWORD + " rotated", "abcdefghijklmnop", "wrong guess here"]
    client.post("/api/password", json={"current": PASSWORD, "new": secrets[1]})
    client.put("/api/admin/email", json={"provider": "gmail", "address": "budget.app@gmail.com", "password": secrets[2],
                                         "app_url": "https://budget.example.com"})
    client.post("/api/password", json={"current": secrets[3], "new": "x" * 20})
    c = db.connect()
    logged = " ".join(str(v) for t in ("security_events", "login_events") for r in c.execute(f"SELECT * FROM {t}") for v in tuple(r))
    c.close()
    printed = capsys.readouterr()
    for s in secrets:
        assert s not in logged and s not in printed.out and s not in printed.err
    assert "Changed the email settings" in logged


def test_a_failed_backup_alert_is_logged_not_swallowed():
    from pathlib import Path
    src = (Path(__file__).parent.parent / "app" / "main.py").read_text()
    loop = src.split("def _backup_loop():", 1)[1].split("\n\n\n", 1)[0]
    assert "pass\n" not in loop and 'print(f"backup alert failed:' in loop
