"""Running it in a container: secrets from files, an older image refusing a newer database,
a clear message when a folder isn't writable, and putting a backup back in one command."""
import os
from pathlib import Path

import pytest

from app import __main__ as cli, db, envfiles


def test_secrets_can_come_from_files(tmp_path):
    secret = tmp_path / "smtp_password"
    secret.write_text("app pass word\n")
    env = {"SMTP_PASSWORD_FILE": str(secret), "SMTP_HOST": "smtp.example.test"}
    envfiles.load(env)
    assert env["SMTP_PASSWORD"] == "app pass word"   # the file's newline is dropped, inner spaces kept
    assert env["SMTP_HOST"] == "smtp.example.test"   # plain settings still work beside it


def test_a_secret_set_twice_or_missing_stops_the_app(tmp_path):
    secret = tmp_path / "s"
    secret.write_text("x")
    with pytest.raises(SystemExit, match="Keep one"):
        envfiles.load({"SMTP_PASSWORD": "a", "SMTP_PASSWORD_FILE": str(secret)})
    with pytest.raises(SystemExit, match="Can't read SMTP_PASSWORD_FILE"):
        envfiles.load({"SMTP_PASSWORD_FILE": str(tmp_path / "nope")})


def test_the_key_file_setting_is_left_alone(tmp_path):
    env = {"BUDGET_KEY_FILE": str(tmp_path / "budget.key")}
    envfiles.load(env)
    assert env == {"BUDGET_KEY_FILE": str(tmp_path / "budget.key")}


def test_an_older_image_wont_open_a_newer_database(tmp_path):
    path = str(tmp_path / "t.db")
    c = db.init(path)
    c.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    c.close()
    with pytest.raises(SystemExit, match="newer version of the app"):
        db.init(path)
    assert db.version(path) == db.SCHEMA_VERSION + 1   # nothing was changed


def test_a_folder_it_cant_write_says_why(tmp_path, monkeypatch):
    def refuse(self, data):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(Path, "write_bytes", refuse)
    with pytest.raises(SystemExit, match="PUID and PGID"):
        db.check_writable(tmp_path, "the database")


def _households(c):
    return [r[0] for r in c.execute("SELECT name FROM households ORDER BY id")]


def test_restore_puts_a_backup_back_and_keeps_the_current_one(client, tmp_path, monkeypatch):
    folder = tmp_path / "backups"
    monkeypatch.setattr("app.main.BACKUP_DIR", str(folder))
    c = db.connect()
    db.backup(c, folder)                       # today's daily copy: just "Home"
    db.create_household(c, "Added after the backup")
    c.commit()
    c.close()
    assert cli.main(["restore", "latest"]) == 0
    c = db.connect()
    assert _households(c) == ["Home"]
    c.close()
    kept = [p for p in folder.glob("before-restore-*.db")]
    assert len(kept) == 1
    assert cli.main(["restore", kept[0].name]) == 0   # and the restore itself can be undone, even in the same second
    c = db.connect()
    assert "Added after the backup" in _households(c)
    c.close()
    assert len(list(folder.glob("before-restore-*.db"))) == 2   # each restore keeps its own copy


def test_restore_refuses_what_it_shouldnt_use(client, tmp_path, monkeypatch, capsys):
    folder = tmp_path / "backups"
    folder.mkdir()
    monkeypatch.setattr("app.main.BACKUP_DIR", str(folder))
    with pytest.raises(SystemExit, match="No daily backups"):
        cli.main(["restore", "latest"])
    with pytest.raises(SystemExit, match="No backup called"):
        cli.main(["restore", "../t.db"])          # only names in the backups folder
    (folder / "budget-2026-01-01.db").write_bytes(b"not a database at all, just some bytes" * 50)
    with pytest.raises(SystemExit, match="Can't open"):
        cli.main(["restore", "latest"])
    assert cli.main(["restore"]) == 0             # no name: lists what's there
    assert "budget-2026-01-01.db" in capsys.readouterr().out
