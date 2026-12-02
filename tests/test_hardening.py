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
