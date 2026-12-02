"""Limits that keep the server up and locks that can be cleared."""
import threading
import time

from app import auth


def test_no_more_than_two_password_hashes_at_once(monkeypatch):
    running, most = [0], [0]
    lock = threading.Lock()

    class SlowScrypt:
        def __init__(self, **kw):
            pass

        def derive(self, data):
            with lock:
                running[0] += 1
                most[0] = max(most[0], running[0])
            time.sleep(0.05)
            with lock:
                running[0] -= 1
            return b"x" * 32

    monkeypatch.setattr(auth, "Scrypt", SlowScrypt)
    threads = [threading.Thread(target=auth.hash_password, args=("a long password",)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most[0] == 2


JSON = {"Content-Type": "application/json"}


def _megabytes(n):
    for _ in range(n):
        yield b" " * (1024 * 1024)


def test_a_body_sent_in_chunks_cant_get_past_the_size_limit(anon):
    r = anon.post("/api/login", content=_megabytes(8), headers=JSON)   # no Content-Length at all
    assert r.status_code == 413
    assert anon.post("/api/login", content=_megabytes(5), headers=JSON).status_code == 422   # under it: read as usual


def test_a_bad_content_length_is_a_400_not_a_crash(anon):
    for bad in ("abc", "-5"):
        r = anon.post("/api/login", content=b'{"username":"a","password":"b"}', headers={**JSON, "Content-Length": bad})
        assert r.status_code == 400, bad
    r = anon.post("/api/login", content=b"{}", headers={**JSON, "Content-Length": str(7 * 1024 * 1024)})
    assert r.status_code == 413
