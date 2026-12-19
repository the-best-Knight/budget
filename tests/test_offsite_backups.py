"""3-2-1 backups: the off-site copy script only ever sends encrypted files and never the key,
and verify-backup is a restore test that doesn't touch the live database."""
import sqlite3
import subprocess
from pathlib import Path

import pytest

from app import db, main

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "budget-offsite-backup.sh"


def _run(*args):
    return subprocess.run(["sh", str(SCRIPT), *map(str, args)], capture_output=True, text=True)


def _fake_encrypted(path, data=b"\x8f\x01not sqlite at all"):
    path.write_bytes(data)


def test_only_encrypted_files_are_copied(tmp_path):
    src, dest = tmp_path / "backups", tmp_path / "offsite"
    src.mkdir()
    _fake_encrypted(src / "budget-2026-12-01.db")
    c = sqlite3.connect(src / "before-encryption-2026-11-01.db"); c.execute("CREATE TABLE t (x)"); c.close()
    r = _run(src, dest)
    assert r.returncode == 1 and "not encrypted" in r.stderr
    assert sorted(p.name for p in dest.iterdir()) == ["budget-2026-12-01.db"]


def test_it_refuses_when_the_key_is_in_the_backups_folder(tmp_path):
    src = tmp_path / "backups"; src.mkdir()
    _fake_encrypted(src / "budget-2026-12-01.db")
    (src / "budget.key").write_text("x" * 64)
    r = _run(src, tmp_path / "offsite")
    assert r.returncode == 2 and "key" in r.stderr
    assert not (tmp_path / "offsite").exists()


def test_it_keeps_the_newest_daily_copies_and_every_named_one(tmp_path):
    src, dest = tmp_path / "backups", tmp_path / "offsite"
    src.mkdir()
    for d in range(1, 6):
        _fake_encrypted(src / f"budget-2026-12-0{d}.db")
    _fake_encrypted(src / "before-v15-2026-11-01.db")
    assert _run(src, dest, 3).returncode == 0
    assert sorted(p.name for p in dest.iterdir()) == ["before-v15-2026-11-01.db", "budget-2026-12-03.db",
                                                      "budget-2026-12-04.db", "budget-2026-12-05.db"]
    assert _run(src, dest, 3).returncode == 0   # again: nothing new to copy, still fine


@pytest.fixture
def keyed(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_KEY", None)
    db.load_key(str(tmp_path / "budget.key"))
    yield
    db._KEY = None


def test_verify_backup_passes_a_good_backup(tmp_path, keyed):
    conn = db.init(str(tmp_path / "live.db"))
    conn.execute("INSERT INTO households (name) VALUES ('Home')"); conn.commit()
    made = Path(db.backup(conn, str(tmp_path / "backups"))); conn.close()
    r = db.verify_backup(made)
    assert r["rows"]["households"] == 1 and r["version"] == db.SCHEMA_VERSION


def test_verify_backup_names_the_problem(tmp_path, keyed):
    with pytest.raises(RuntimeError, match="No backup"):
        db.verify_backup(tmp_path / "missing.db")
    bad = tmp_path / "budget-2026-12-01.db"; bad.write_bytes(b"\x00" * 4096)
    with pytest.raises(RuntimeError, match="wouldn't open|damaged"):
        db.verify_backup(bad)
    c = sqlite3.connect(tmp_path / "plain.db"); c.execute("CREATE TABLE t (x)"); c.close()
    with pytest.raises(RuntimeError, match="isn't encrypted"):
        db.verify_backup(tmp_path / "plain.db")


def test_the_command_checks_the_newest_backup(tmp_path, keyed, monkeypatch, capsys):
    from app import __main__ as cli
    live = tmp_path / "live.db"
    monkeypatch.setattr(db, "DB_PATH", str(live))
    monkeypatch.setattr(db, "load_key", lambda *a: db._KEY)
    backups = tmp_path / "backups"
    monkeypatch.setattr(main, "BACKUP_DIR", str(backups))
    conn = db.init(str(live)); db.backup(conn, str(backups)); conn.close()
    assert cli.main(["verify-backup"]) == 0
    assert capsys.readouterr().out.startswith("OK: budget-")
    assert cli.main(["verify-backup", "../live.db"]) == 1   # only files in the backups folder
