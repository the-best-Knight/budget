"""Who is asking.

AUTH_MODE=password (default): usernames and passwords stored in the app. Passwords are hashed
with scrypt. Logins create a random session token; the browser keeps it in an HttpOnly cookie
and the database keeps only its SHA-256, so a stolen database can't be used to log in.

AUTH_MODE=cloudflare: the app sits behind Cloudflare Access. Every request must carry a valid
Cf-Access-Jwt-Assertion header; the email in it is the username. No passwords are stored.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import time

import jwt
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import HTTPException, Request

MODE = os.environ.get("AUTH_MODE", "password").strip().lower()
TEAM = os.environ.get("CF_ACCESS_TEAM_DOMAIN", "").rstrip("/")
AUD = os.environ.get("CF_ACCESS_AUD", "")

COOKIE = "budget_session"
SESSION_SECONDS = 30 * 24 * 3600
USERNAME_RE = re.compile(r"^[A-Za-z0-9._@+-]{3,60}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 256

# Set at startup when there are no users yet; printed to the container log.
SETUP_CODE = None

_jwks = None


def check_config():
    if MODE not in ("password", "cloudflare"):
        raise RuntimeError("AUTH_MODE must be 'password' or 'cloudflare'.")
    if MODE == "cloudflare":
        if not (TEAM and AUD):
            raise RuntimeError("AUTH_MODE=cloudflare needs CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUD.")
        if not TEAM.startswith("https://"):
            raise RuntimeError("CF_ACCESS_TEAM_DOMAIN must start with https://")


def new_setup_code():
    raw = base64.b32encode(secrets.token_bytes(10)).decode()
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def setup_code_ok(code):
    return SETUP_CODE is not None and hmac.compare_digest((code or "").strip().upper(), SETUP_CODE)


# ---------- passwords ----------
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1


def _kdf(password, salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P):
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(password.encode())


def hash_password(password):
    salt = secrets.token_bytes(16)
    key = _kdf(password, salt)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(key)}"


def verify_password(password, stored):
    try:
        algo, n, r, p, salt, key = stored.split("$")
        if algo != "scrypt":
            return False
        got = _kdf(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(key))
    except (ValueError, AttributeError, TypeError):
        return False


_DUMMY = None


def _burn_time(password):
    """Hash anyway for unknown users, so response time doesn't reveal which usernames exist."""
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("not-a-real-password")
    verify_password(password, _DUMMY)


def check_new_password(password):
    if not (MIN_PASSWORD <= len(password or "") <= MAX_PASSWORD):
        raise HTTPException(422, f"Passwords need at least {MIN_PASSWORD} characters.")


def check_username(name):
    if MODE == "cloudflare":
        if "@" not in name or len(name) > 254:
            raise HTTPException(422, "With Cloudflare login, the username is the person's email address.")
    elif not USERNAME_RE.match(name):
        raise HTTPException(422, "Usernames are 3 to 60 letters, numbers, or . _ @ + -")


# ---------- login rate limit (per username, in memory) ----------
MAX_FAILURES, WINDOW = 5, 15 * 60
_failures = {}


def _recent(name):
    now = time.time()
    hits = [t for t in _failures.get(name, []) if now - t < WINDOW]
    _failures[name] = hits
    return hits


def login(conn, username, password):
    """Return the user row, or raise 401 / 429."""
    name = (username or "").strip().lower()
    if len(_recent(name)) >= MAX_FAILURES:
        raise HTTPException(429, "Too many wrong passwords. Wait 15 minutes and try again.")
    row = conn.execute("SELECT * FROM users WHERE username = ?", (name,)).fetchone()
    if row is None or not row["password_hash"]:
        _burn_time(password or "")
        ok = False
    else:
        ok = verify_password(password or "", row["password_hash"])
    if not ok:
        _failures[name].append(time.time())
        raise HTTPException(401, "Wrong username or password.")
    _failures.pop(name, None)
    return row


# ---------- sessions ----------
def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)",
                 (_digest(token), user_id, now + SESSION_SECONDS))
    conn.commit()
    return token


def end_session(conn, token):
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_digest(token),))
        conn.commit()


def end_other_sessions(conn, user_id, keep_token=None):
    conn.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                 (user_id, _digest(keep_token) if keep_token else ""))
    conn.commit()


def is_https(request):
    """True when the browser connected over HTTPS, directly or through a proxy like cloudflared.
    On plain http (localhost, or the NAS's LAN address) a Secure cookie would be thrown away by
    the browser and nobody could log in. A faked header only makes the faker's own cookie stricter."""
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https" or '"https"' in request.headers.get("cf-visitor", "")


def set_cookie(response, request, token):
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, path="/", httponly=True,
                        samesite="lax", secure=is_https(request))


def clear_cookie(response, request):
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="lax", secure=is_https(request))


# ---------- Cloudflare Access ----------
def _jwk_client():
    global _jwks
    if _jwks is None:
        _jwks = jwt.PyJWKClient(f"{TEAM}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)
    return _jwks


def verify_token(token):
    key = _jwk_client().get_signing_key_from_jwt(token).key
    claims = jwt.decode(token, key, algorithms=["RS256"], audience=AUD, issuer=TEAM,
                        options={"require": ["exp", "iat", "aud", "iss"]})
    email = claims.get("email")
    if not email:
        raise jwt.InvalidTokenError("token has no email (service tokens are not allowed)")
    return email.lower()


def access_email(request):
    token = request.headers.get("cf-access-jwt-assertion")
    if not token:
        raise HTTPException(401, "Missing Cloudflare Access token.")
    try:
        return verify_token(token)
    except (jwt.PyJWTError, jwt.PyJWKClientError):
        raise HTTPException(401, "Cloudflare Access token is not valid.")


# ---------- who is this request ----------
def current_user(request: Request, conn):
    """The user row, or None when nobody is logged in. In Cloudflare mode a bad token raises 401
    and a valid token for someone not added yet raises 403."""
    if MODE == "cloudflare":
        email = access_email(request)
        row = conn.execute("SELECT * FROM users WHERE username = ?", (email,)).fetchone()
        if row is None:
            raise HTTPException(403, f"{email} hasn't been added to this budget yet. Ask the admin.")
        return row
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return conn.execute("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
                        "WHERE s.token_hash = ? AND s.expires_at > ?",
                        (_digest(token), int(time.time()))).fetchone()
