"""Runs the Budget server's own Python code inside the iPhone app (in Pyodide), with no network.

The page's requests to /api/... are handed to the same FastAPI app the server runs, in memory.
There is one person on the phone, signed in for good, so there's no password or session.
The database is one SQLite file that phone.js saves to the phone's storage after each change.
"""
import json
import os
import sys
import traceback
import types

DB_FILE = "/data/budget.db"
os.environ["BUDGET_DB"] = DB_FILE
os.environ["BACKUP_DIR"] = ""          # phone.js keeps the file; no backup thread (Pyodide has no threads)
os.environ.pop("BUDGET_KEY_FILE", None)  # iOS keeps the app's files encrypted on the phone
os.environ["AUTH_MODE"] = "password"

# The server hashes passwords with the cryptography library, which isn't built for Pyodide.
# Nothing on the phone uses passwords, so a stand-in that refuses is enough. PyJWT is imported
# first so it sees no cryptography at all and leaves out the algorithms that need it.
import jwt  # noqa: E402,F401

for name in ("cryptography", "cryptography.hazmat", "cryptography.hazmat.primitives",
             "cryptography.hazmat.primitives.kdf", "cryptography.hazmat.primitives.kdf.scrypt"):
    sys.modules.setdefault(name, types.ModuleType(name))


class _NoScrypt:
    def __init__(self, *a, **k):
        raise RuntimeError("Passwords aren't used on the phone.")


sys.modules["cryptography.hazmat.primitives.kdf.scrypt"].Scrypt = _NoScrypt

# Pyodide has no threads. FastAPI runs plain (non-async) routes in a worker thread; here they run
# in place, one request at a time, which is all a phone with one person needs.
import anyio.to_thread  # noqa: E402


async def _run_here(func, *args, abandon_on_cancel=False, cancellable=None, limiter=None):
    return func(*args)


anyio.to_thread.run_sync = _run_here

from app import auth, db  # noqa: E402
from app import main  # noqa: E402

PHONE_USER = "me"


def start():
    """Open (or create) the database and make sure the phone's one person exists."""
    os.makedirs(os.path.dirname(DB_FILE), exist_ok=True)
    conn = db.init(backup_dir=None)
    try:
        # The server keeps a write-ahead log beside the file. Here the whole file is saved after
        # each change, so it must hold everything by itself.
        conn.execute("PRAGMA journal_mode = DELETE")
        if db.user_count(conn) == 0:
            db.add_user(conn, PHONE_USER, "My budget", is_admin=True, server_admin=True)
    finally:
        conn.close()


def _me(request, conn):
    return conn.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()


auth.current_user = _me


async def request(method, path, body=None):
    """One request to the app, the way a browser would send it. Returns (status, headers, text)."""
    raw = body.encode() if isinstance(body, str) else b""   # JS null or undefined: no body
    path, _, query = path.partition("?")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method.upper(),
        "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": query.encode(),
        "root_path": "", "server": ("localhost", 80), "client": ("127.0.0.1", 0),
        "headers": [(b"host", b"localhost"), (b"content-type", b"application/json"),
                    (b"content-length", str(len(raw)).encode())],
    }
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": raw, "more_body": False}

    status, headers, chunks = 500, [], []

    async def send(message):
        nonlocal status, headers
        if message["type"] == "http.response.start":
            status = message["status"]
            headers = [(k.decode(), v.decode()) for k, v in message.get("headers", [])]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    try:
        await main.app(scope, receive, send)
    except Exception:
        # The app has already answered 500 for a crash; keep that answer and show why in the log.
        traceback.print_exc()
        if not chunks:
            status, headers, chunks = 500, [("content-type", "application/json")], [b'{"detail": "Internal Server Error"}']
    text = b"".join(chunks).decode("utf-8", "replace")
    if path == "/api/session" and status == 200:
        text = _as_phone(text)
    return json.dumps([status, dict(headers), text])


def _as_phone(text):
    """Tell the screens they're on a phone. Sign-in, passwords, people, email and backups belong to
    a server, so the page hides them when the mode is "phone" and the one person isn't an admin.
    Only what the page is told changes: on the phone the person can still change everything."""
    sess = json.loads(text)
    sess["mode"] = "phone"
    sess["email_reset"] = False
    if sess.get("user"):
        sess["user"]["is_admin"] = False
        sess["user"]["server_admin"] = False
    return json.dumps(sess)
