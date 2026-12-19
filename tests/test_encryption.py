import sqlite3

import pytest

from app import db


@pytest.fixture
def keyed(tmp_path, monkeypatch):
    """Encryption on, with a fresh key file, for one test."""
    monkeypatch.setattr(db, "_KEY", None)
    key = db.load_key(str(tmp_path / "secrets" / "budget.key"))
    yield key
    db._KEY = None


def test_key_file_is_made_once_and_kept_private(tmp_path, keyed):
    f = tmp_path / "secrets" / "budget.key"
    assert f.read_text().strip() == keyed and len(keyed) == 64
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert db.load_key(str(f)) == keyed   # loading again keeps the same key


def test_the_file_on_disk_is_unreadable_without_the_key(tmp_path, keyed):
    path = tmp_path / "budget.db"
    conn = db.init(str(path))
    conn.execute("INSERT INTO households (name) VALUES ('Secret household name')")
    conn.commit(); conn.close()
    raw = path.read_bytes()
    assert not raw.startswith(b"SQLite format 3") and b"Secret household" not in raw
    with pytest.raises(sqlite3.DatabaseError):
        sqlite3.connect(path).execute("SELECT * FROM households").fetchall()
    assert db.connect(str(path)).execute("SELECT name FROM households").fetchone()[0] == "Secret household name"


def test_a_wrong_key_cant_open_it(tmp_path, keyed, monkeypatch):
    path = tmp_path / "budget.db"
    db.init(str(path)).close()
    monkeypatch.setattr(db, "_KEY", "0" * 64)
    with pytest.raises(db.DatabaseError):
        db.connect(str(path)).execute("SELECT COUNT(*) FROM households").fetchone()


def test_an_existing_plain_database_is_converted(tmp_path, monkeypatch):
    path, backups = tmp_path / "budget.db", tmp_path / "backups"
    monkeypatch.setattr(db, "_KEY", None)
    conn = db.init(str(path))
    conn.execute("INSERT INTO households (name) VALUES ('Home')")
    conn.commit(); conn.close()
    assert db.is_plaintext(path)
    db.load_key(str(tmp_path / "budget.key"))
    try:
        conn = db.init(str(path), backup_dir=str(backups))
        assert not db.is_plaintext(path)
        assert conn.execute("SELECT name FROM households").fetchone()[0] == "Home"
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert db.plain_copies(str(backups), str(tmp_path)) == []   # checked, then no plain copy kept anywhere
        assert not (tmp_path / "budget.encrypting").exists()
    finally:
        db._KEY = None


def test_a_conversion_that_doesnt_check_out_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "budget.db"
    monkeypatch.setattr(db, "_KEY", None)
    conn = db.init(str(path))
    conn.execute("INSERT INTO households (name) VALUES ('Home')")
    conn.commit(); conn.close()
    db.load_key(str(tmp_path / "budget.key"))
    calls = []
    real = db._row_counts
    def off_by_one(c):   # the second count (the encrypted copy) comes out different
        calls.append(1)
        out = real(c)
        if len(calls) == 2:
            out["households"] += 1
        return out
    monkeypatch.setattr(db, "_row_counts", off_by_one)
    try:
        with pytest.raises(RuntimeError, match="nothing was changed"):
            db.encrypt_existing(str(path))
        assert db.is_plaintext(path) and not (tmp_path / "budget.encrypting").exists()
    finally:
        db._KEY = None


def test_old_plain_copies_are_found_and_removed(tmp_path, keyed, monkeypatch):
    live = tmp_path / "budget.db"
    monkeypatch.setattr(db, "DB_PATH", str(live))
    db.init(str(live)).close()
    backups = tmp_path / "backups"; backups.mkdir()
    plain = sqlite3.connect(backups / "before-encryption-2026-12-01.db"); plain.execute("CREATE TABLE t (x)"); plain.close()
    plain = sqlite3.connect(backups / "before-v15-2026-11-01.db"); plain.execute("CREATE TABLE t (x)"); plain.close()
    conn = db.connect(str(live)); db.backup(conn, str(backups)); conn.close()   # an encrypted backup stays
    assert [x.name for x in db.plain_copies(str(backups))] == ["before-encryption-2026-12-01.db", "before-v15-2026-11-01.db"]
    assert sorted(db.remove_plain_copies(str(backups))) == ["before-encryption-2026-12-01.db", "before-v15-2026-11-01.db"]
    assert db.plain_copies(str(backups)) == [] and len(list(backups.glob("budget-*.db"))) == 1


def test_plain_copies_are_kept_without_encryption(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_KEY", None)
    with pytest.raises(RuntimeError):
        db.remove_plain_copies(str(tmp_path))


def test_backups_are_encrypted_too(tmp_path, keyed):
    path = tmp_path / "budget.db"
    conn = db.init(str(path))
    conn.execute("INSERT INTO households (name) VALUES ('Home')")
    conn.commit()
    copy = db.backup(conn, tmp_path / "backups")
    assert not db.is_plaintext(copy)
    assert db.connect(str(copy)).execute("SELECT name FROM households").fetchone()[0] == "Home"
    assert db.version(str(copy)) == db.SCHEMA_VERSION


def test_bad_key_file_stops_the_app(tmp_path, monkeypatch):
    f = tmp_path / "budget.key"
    f.write_text("not a key")
    monkeypatch.setattr(db, "_KEY", None)
    with pytest.raises(SystemExit):
        db.load_key(str(f))


def test_a_missing_key_never_gets_replaced_when_data_is_encrypted(tmp_path, monkeypatch):
    """A lost or unmounted key file must stop the app, not quietly make a new key that can't open the data."""
    import pytest as _pytest
    path, key = tmp_path / "budget.db", tmp_path / "secrets" / "budget.key"
    monkeypatch.setattr(db, "DB_PATH", str(path))
    monkeypatch.setattr(db, "_KEY", db._KEY)   # snapshot, so the key this test makes doesn't leak into others
    db.load_key(str(key))
    db.init(str(path)).close()
    assert not db.is_plaintext(path)
    key.unlink()
    with _pytest.raises(SystemExit, match="encrypted"):
        db.load_key(str(key))
    assert not key.exists()   # nothing new was written in its place
