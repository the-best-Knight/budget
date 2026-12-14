"""Unencrypted copies in the backups folder: the server's admin sees how many and can remove them."""
import sqlite3

from app import db, main
from conftest import PASSWORD

H = {"Content-Type": "application/json"}


def _plain(folder, name):
    c = sqlite3.connect(folder / name); c.execute("CREATE TABLE t (x)"); c.close()


def test_server_admin_removes_plain_copies(client, tmp_path, monkeypatch):
    if not db.encrypted():
        assert client.delete("/api/admin/backups/plain", headers=H).status_code == 409   # nothing safer to keep instead
        return
    backups = tmp_path / "backups"; backups.mkdir()
    monkeypatch.setattr(main, "BACKUP_DIR", str(backups))
    _plain(backups, "before-encryption-2026-12-01.db")
    assert client.get("/api/admin/backups").json()["plain_copies"] == 1
    r = client.delete("/api/admin/backups/plain", headers=H)
    assert r.status_code == 200 and r.json() == {"removed": ["before-encryption-2026-12-01.db"]}
    assert client.get("/api/admin/backups").json()["plain_copies"] == 0


def test_only_the_server_admin_can_remove_them(client):
    token = client.post("/api/admin/invites", json={"where": "new"}).json()["token"]
    client.post("/api/logout", json={})
    assert client.post("/api/invite/accept", json={"token": token, "username": "pat", "password": PASSWORD, "household": "Pat's"}).status_code == 200
    assert client.delete("/api/admin/backups/plain", headers=H).status_code == 403


def test_the_command_removes_them(tmp_path, monkeypatch, capsys):
    from app import __main__ as cli
    live = tmp_path / "budget.db"
    monkeypatch.setattr(db, "DB_PATH", str(live))
    monkeypatch.setattr(db, "_KEY", None)
    db.load_key(str(tmp_path / "budget.key"))
    try:
        db.init(str(live)).close()
        backups = tmp_path / "backups"; backups.mkdir()
        monkeypatch.setattr(main, "BACKUP_DIR", str(backups))
        _plain(backups, "before-encryption-2026-12-01.db")
        monkeypatch.setattr(db, "load_key", lambda *a: db._KEY)   # keep this test's key
        assert cli.main(["remove-plain-copies"]) == 0
        assert "before-encryption-2026-12-01.db" in capsys.readouterr().out
        assert not (backups / "before-encryption-2026-12-01.db").exists()
    finally:
        db._KEY = None
