import pytest
from fastapi.testclient import TestClient

from app import auth, db, main


@pytest.fixture
def conn(tmp_path):
    c = db.init(str(tmp_path / "t.db"))
    yield c
    c.close()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.setattr(main, "BACKUP_DIR", "")
    monkeypatch.setattr(auth, "DEV_USER", "me@example.com")
    monkeypatch.setattr(auth, "TEAM", "")
    monkeypatch.setattr(auth, "AUD", "")
    with TestClient(main.app, base_url="http://localhost") as c:
        yield c
