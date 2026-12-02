"""Limits that keep the server up and locks that can be cleared."""
import threading
import time

from app import auth, db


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


def _lock(conn, name, tries):
    for _ in range(tries):
        auth.failed(conn, name, None, "10.0.0.9", "test")


def test_a_lock_never_lasts_more_than_an_hour(client):
    conn = db.connect()
    _lock(conn, "admin", 40)
    assert auth.locked_until(conn, "admin") - time.time() <= 3600
    conn.close()


def test_unlock_and_reset_password_on_the_server_clear_a_lock(client, monkeypatch, capsys):
    from app import __main__ as cli
    conn = db.connect()
    _lock(conn, "admin", 5)
    assert auth.locked_until(conn, "admin") > time.time()
    assert cli.main(["unlock", "admin"]) == 0
    assert auth.locked_until(conn, "admin") == 0
    _lock(conn, "admin", 5)
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": "another good password")
    assert cli.main(["reset-password", "admin"]) == 0
    assert auth.locked_until(conn, "admin") == 0
    assert cli.main(["unlock", "nobody-here"]) == 1
    conn.close()
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": "admin", "password": "another good password"}).status_code == 200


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


HTTPS = {"Host": "budget.example.org", "X-Forwarded-Proto": "https"}


def test_over_https_the_cookie_is_host_only_and_hsts_is_on(client):
    from conftest import PASSWORD
    client.post("/api/logout", json={})
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD}, headers=HTTPS)
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(auth.SECURE_COOKIE + "=") and "secure" in cookie.lower() and "domain" not in cookie.lower()
    assert r.headers["strict-transport-security"] == "max-age=31536000"
    token = cookie.split(";")[0].split("=", 1)[1]
    client.cookies.clear()   # the test client won't send a Secure cookie over its plain-http address
    s = client.get("/api/session", headers={**HTTPS, "Cookie": f"{auth.SECURE_COOKIE}={token}"}).json()
    assert s["user"]["username"] == "admin"
    out = client.post("/api/logout", json={}, headers={**HTTPS, "Cookie": f"{auth.SECURE_COOKIE}={token}"})
    assert auth.SECURE_COOKIE in out.headers["set-cookie"] and "max-age=0" in out.headers["set-cookie"].lower()
    assert client.get("/api/session", headers={**HTTPS, "Cookie": f"{auth.SECURE_COOKIE}={token}"}).json()["user"] is None


def test_plain_http_keeps_the_old_cookie_and_no_hsts(client):
    from conftest import PASSWORD
    client.post("/api/logout", json={})
    r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
    assert r.headers["set-cookie"].startswith(auth.COOKIE + "=")
    assert "strict-transport-security" not in r.headers
    assert client.get("/api/state").status_code == 200   # signed in with the old name, like phones are today
