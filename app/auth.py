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
import ipaddress
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import HTTPException, Request

MODE = os.environ.get("AUTH_MODE", "password").strip().lower()
TEAM = os.environ.get("CF_ACCESS_TEAM_DOMAIN", "").rstrip("/")
AUD = os.environ.get("CF_ACCESS_AUD", "")

COOKIE = "budget_session"
# Over HTTPS the cookie is named __Host-..., which browsers only accept when it's Secure, for the
# whole site and not shareable with subdomains. Plain http on the LAN can't use that prefix.
SECURE_COOKIE = "__Host-" + COOKIE
# Sessions (approved by the owner): signed out after 14 days without a visit, and
# after 30 days however active. Server-admin changes, turning off someone's two-step and a data
# export need the password typed within the last 15 minutes on that device.
SESSION_SECONDS = 30 * 24 * 3600
SESSION_IDLE = 14 * 24 * 3600
REAUTH_SECONDS = 15 * 60
USERNAME_RE = re.compile(r"^[A-Za-z0-9._@+-]{3,60}$")
# NIST SP 800-63B-4: 15 characters when the password is the only factor, 8 with two-step or a
# passkey, up to 256, no rules about character types, and no common or leaked passwords.
MIN_PASSWORD, MIN_WITH_SECOND_FACTOR, MAX_PASSWORD = 15, 8, 256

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


# Each hash uses about 32 MB (128 * n * r bytes). Two at a time keeps a burst of sign-ins from
# running the container out of memory; the rest wait their turn.
HASH_SLOTS = threading.BoundedSemaphore(2)


def _kdf(password, salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P):
    with HASH_SLOTS:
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


_COMMON = None


def _common():
    """About 38,000 common and leaked passwords (8+ characters, lowercased), from the SecLists
    xato-net list. Loaded once, checked offline: no password ever leaves the server."""
    global _COMMON
    if _COMMON is None:
        import gzip
        with gzip.open(Path(__file__).parent / "blocklist" / "common-passwords.txt.gz", "rt", encoding="utf-8") as f:
            _COMMON = frozenset(line.strip() for line in f if line.strip())
    return _COMMON


def has_second_factor(conn, user):
    """Two-step sign-in or at least one passkey."""
    if conn is None or user is None:
        return False
    return bool(user["totp_on"]) or conn.execute("SELECT 1 FROM passkeys WHERE user_id = ?", (user["id"],)).fetchone() is not None


def min_password(conn=None, user=None):
    return MIN_WITH_SECOND_FACTOR if has_second_factor(conn, user) else MIN_PASSWORD


def password_problem(password, minimum=MIN_PASSWORD, username=""):
    """What's wrong with a new password, in plain words, or None."""
    p = password or ""
    if len(p) < minimum:
        return (f"Passwords need at least {minimum} characters. A few random words work well." if minimum == MIN_PASSWORD
                else f"Passwords need at least {minimum} characters.")
    if len(p) > MAX_PASSWORD:
        return f"Passwords can be at most {MAX_PASSWORD} characters."
    low = p.lower()
    name = (username or "").strip().lower()
    if len(name) >= 3 and name.split("@")[0] in low:
        return "Don't put your username in your password."
    if low in _common() or len(set(low)) == 1:
        return "That password is on a list of common or leaked passwords. Pick something less guessable."
    return None


def check_new_password(password, conn=None, user=None, username=""):
    """Raise 422 unless the password meets the rules. With a user, their second factor lowers
    the minimum to 8 and their username can't be in it."""
    problem = password_problem(password, min_password(conn, user), username or (user["username"] if user is not None else ""))
    if problem:
        raise HTTPException(422, problem)


def check_username(name):
    if MODE == "cloudflare":
        if "@" not in name or len(name) > 254:
            raise HTTPException(422, "With Cloudflare login, the username is the person's email address.")
    elif not USERNAME_RE.match(name):
        raise HTTPException(422, "Usernames are 3 to 60 letters, numbers, or . _ @ + -")


# ---------- sign-in protection ----------
# Every try is written down, so a lock survives a restart. Wrong tries in a row lock the
# username (whether or not it exists, so locks don't reveal which accounts are real), each
# time for longer. One device trying many usernames is slowed down too.
LOCK_STEPS = ((15, 3600), (10, 3600), (5, 15 * 60))   # wrong tries in a row -> how long it's locked; never more than an hour,
# so a stranger can't keep the owner out for a day (the lock is per username, so guessing stays slow)
MAX_FAILURES = LOCK_STEPS[-1][0]
IP_MAX, IP_WINDOW = 20, 15 * 60
KEEP_EVENTS = 90 * 24 * 3600


def _proxies(text):
    """TRUSTED_PROXIES: addresses or ranges, separated by commas, like 172.18.0.0/16. A typo
    stops the app at startup instead of quietly trusting nothing (or everything)."""
    out = []
    for part in (text or "").replace(" ", "").split(","):
        if part:
            try:
                out.append(ipaddress.ip_network(part, strict=False))
            except ValueError:
                raise RuntimeError(f"TRUSTED_PROXIES has an entry that isn't an address or range: {part!r}")
    return out


TRUSTED_PROXIES = _proxies(os.environ.get("TRUSTED_PROXIES", ""))


def _trusted(host):
    """Whether a request from this address may tell us the visitor's real address. Only the proxies
    listed in TRUSTED_PROXIES, like the cloudflared container. With none listed, nobody, except with
    AUTH_MODE=cloudflare, where every request already carries a signed Cloudflare token."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    if TRUSTED_PROXIES:
        return any(addr in net for net in TRUSTED_PROXIES)
    return MODE == "cloudflare" and (addr.is_private or addr.is_loopback)


def client_ip(request):
    """Who is signing in: the address the request came from. Behind a trusted proxy (the Cloudflare
    tunnel) every request comes from the proxy, so the visitor's address comes from its header
    then. Anyone else's header is ignored, so a device on the network can't pretend to be another."""
    host = request.client.host if request and request.client else ""
    cf = (request.headers.get("cf-connecting-ip") or "").strip() if request else ""
    if cf and _trusted(host):
        try:
            return str(ipaddress.ip_address(cf))
        except ValueError:
            pass   # not an address: fall back to the proxy's own
    return host[:64]


def _fails(conn, name):
    """Times of the wrong tries since the last good sign-in, email reset or admin unlock, oldest first.
    Asking for a reset link (3) does not count: anyone can ask, so it must not clear a lock."""
    return [r[0] for r in conn.execute(
        "SELECT at FROM login_events WHERE username = ? AND result = 0 AND id > "
        "COALESCE((SELECT MAX(id) FROM login_events WHERE username = ? AND result IN (1, 2)), 0) ORDER BY id",
        (name, name))]


def _lock_at(n):
    """The try that set the current lock (5th, 10th, 15th, then every 5th) and how long it lasts."""
    if n < MAX_FAILURES:
        return None, 0
    if n >= 15:
        return 15 + (n - 15) // 5 * 5, LOCK_STEPS[0][1]
    k, secs = next((k, secs) for k, secs in LOCK_STEPS if n >= k)
    return k, secs


def locked_until(conn, name):
    """Five wrong tries lock for 15 minutes. After that, every five more lock for an hour."""
    times = _fails(conn, (name or "").strip().lower())
    k, secs = _lock_at(len(times))
    return times[k - 1] + secs if k else 0


def how_long(seconds):
    m = max(1, round(seconds / 60))
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h = round(m / 60)
    return f"{h} hour{'s' if h != 1 else ''}"


def record(conn, name, user_id, ip, agent, result):
    now = int(time.time())
    conn.execute("INSERT INTO login_events (username, user_id, ip, agent, result, at) VALUES (?,?,?,?,?,?)",
                 (name, user_id, ip or "", (agent or "")[:200], result, now))
    if secrets.randbelow(50) == 0:   # now and then, forget tries older than 90 days
        conn.execute("DELETE FROM login_events WHERE at < ?", (now - KEEP_EVENTS,))
    conn.commit()


def check_device(conn, ip):
    """Only the per-device limit. For guesses that aren't about one account (setup codes,
    invite links), so a stranger can't lock the real owner out."""
    if ip and conn.execute("SELECT COUNT(*) FROM login_events WHERE ip = ? AND result = 0 AND at > ?",
                           (ip, int(time.time()) - IP_WINDOW)).fetchone()[0] >= IP_MAX:
        raise HTTPException(429, "Too many tries from this device. Wait 15 minutes and try again.")


def check_allowed(conn, name, ip):
    """Raise 429 if this username is locked or this device has tried too often."""
    now = int(time.time())
    until = locked_until(conn, name)
    if until > now:
        raise HTTPException(429, f"Too many wrong tries. This account is locked for {how_long(until - now)}.")
    if ip:
        n = conn.execute("SELECT COUNT(*) FROM login_events WHERE ip = ? AND result = 0 AND at > ?", (ip, now - IP_WINDOW)).fetchone()[0]
        if n >= IP_MAX:
            raise HTTPException(429, "Too many sign-in tries from this device. Wait 15 minutes and try again.")


def failed(conn, name, user_id, ip, agent):
    """Write down a wrong try. Returns True when this one just locked the account."""
    record(conn, name, user_id, ip, agent, 0)
    n = len(_fails(conn, name))
    return _lock_at(n)[0] == n


def login(conn, username, password, ip="", agent=""):
    """Return (user row, just_locked). Raises 401 for a wrong password and 429 when locked."""
    name = (username or "").strip().lower()
    check_allowed(conn, name, ip)
    row = conn.execute("SELECT * FROM users WHERE username = ?", (name,)).fetchone()
    if row is None or not row["password_hash"]:
        _burn_time(password or "")
        ok = False
    else:
        ok = verify_password(password or "", row["password_hash"])
    if not ok:
        locked = failed(conn, name, row["id"] if row else None, ip, agent)
        err = HTTPException(401, "Wrong username or password.")
        err.just_locked = locked and row is not None
        err.user = row
        raise err
    if not row["pw_upgrade"] and password_problem(password, min_password(conn, row), row["username"]):
        conn.execute("UPDATE users SET pw_upgrade = 1 WHERE id = ?", (row["id"],))   # asked once, after sign-in
        conn.commit()
    return row


# ---------- sessions ----------
def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at, last_seen, auth_at) VALUES (?,?,?,?,?)",
                 (_digest(token), user_id, now + SESSION_SECONDS, now, now))
    conn.commit()
    return token


def end_session(conn, token):
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_digest(token),))
        conn.commit()


def mark_recent(conn, request):
    """They just proved it's them on this device: the recent sign-in clock starts again."""
    token = session_token(request)
    if token:
        conn.execute("UPDATE sessions SET auth_at = ? WHERE token_hash = ?", (int(time.time()), _digest(token)))
        conn.commit()
        request.state.auth_at = int(time.time())


def is_recent(request):
    return MODE != "password" or time.time() - getattr(request.state, "auth_at", 0) <= REAUTH_SECONDS


def require_recent(request):
    """428 until they type their password again; the page asks and retries."""
    if not is_recent(request):
        raise HTTPException(428, "Type your password again to do that.")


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
    response.set_cookie(SECURE_COOKIE if is_https(request) else COOKIE, token, max_age=SESSION_SECONDS, path="/", httponly=True,
                        samesite="lax", secure=is_https(request))


def clear_cookie(response, request):
    for name in (COOKIE, SECURE_COOKIE):
        if name in request.cookies:
            response.delete_cookie(name, path="/", httponly=True, samesite="lax", secure=name == SECURE_COOKIE or is_https(request))


def session_token(request):
    """The session cookie under either name: an older sign-in keeps working after the update."""
    return request.cookies.get(SECURE_COOKIE) or request.cookies.get(COOKIE)


def session_hash(request):
    """What ties something to this sign-in, so it ends with it. None when Cloudflare Access does the signing in."""
    return _digest(session_token(request) or "") if MODE == "password" else None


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
    token = session_token(request)
    if not token:
        return None
    now = int(time.time())
    s = conn.execute("SELECT user_id, last_seen, auth_at FROM sessions WHERE token_hash = ? AND expires_at > ?",
                     (_digest(token), now)).fetchone()
    if s is None:
        return None
    if now - s["last_seen"] > SESSION_IDLE:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_digest(token),))
        conn.commit()
        return None
    if now - s["last_seen"] > 300:   # at most one write every five minutes
        conn.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, _digest(token)))
        conn.commit()
    request.state.auth_at = s["auth_at"]
    return conn.execute("SELECT * FROM users WHERE id = ?", (s["user_id"],)).fetchone()


# ---------- two-step sign-in (an authenticator app's 6-digit code, RFC 6238) ----------
# Everything runs here: no service, no phone number. The secret lives in the database (which
# is encrypted on disk when a key is set); backup codes are stored only as hashes.
TOTP_STEP, TOTP_DIGITS = 30, 6


def totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(secret, counter):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    mac = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    o = mac[-1] & 15
    return str((int.from_bytes(mac[o:o + 4], "big") & 0x7FFFFFFF) % 10 ** TOTP_DIGITS).zfill(TOTP_DIGITS)


def totp_now(secret, at=None):
    return _hotp(secret, int((at or time.time()) // TOTP_STEP))


def totp_ok(secret, code, user_id=None, at=None, conn=None):
    """A code from now, or one step either side (phone clocks drift). With a user, never the same
    step twice: the step is claimed in the database (users.totp_step), so a code can't be replayed
    after a restart, and two requests racing with one code can't both get in."""
    code = re.sub(r"\s", "", code or "")
    if not secret or not re.fullmatch(r"\d{6}", code):
        return False
    step = int((at or time.time()) // TOTP_STEP)
    for s in (step, step - 1, step + 1):
        if hmac.compare_digest(_hotp(secret, s), code):
            if user_id is None:
                return True
            claimed = conn.execute("UPDATE users SET totp_step = ? WHERE id = ? AND totp_step < ?", (s, user_id, s)).rowcount
            conn.commit()
            return claimed == 1
    return False


def otpauth_uri(secret, username, issuer="Budget"):
    from urllib.parse import quote
    return f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"


BACKUP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_backup_codes(n=10):
    codes = ["".join(secrets.choice(BACKUP_ALPHABET) for _ in range(4)) + "-" + "".join(secrets.choice(BACKUP_ALPHABET) for _ in range(4)) for _ in range(n)]
    return codes, [_code_hash(c) for c in codes]


def _code_hash(code):
    return hashlib.sha256(re.sub(r"[\s-]", "", code.lower()).encode()).hexdigest()


def use_backup_code(stored_json, code):
    """Returns the hashes left after using `code`, or None if it isn't one of them."""
    import json
    hashes = json.loads(stored_json or "[]")
    h = _code_hash(code or "")
    for x in hashes:
        if hmac.compare_digest(x, h):
            return [y for y in hashes if y != x]
    return None


# Signed-in-by-password but waiting for the code: a short-lived ticket, in memory only.
TICKET_SECONDS = 5 * 60
_tickets = {}


def new_ticket(user_id):
    now = time.time()
    for k in [k for k, v in _tickets.items() if v[1] < now]:
        del _tickets[k]
    t = secrets.token_urlsafe(24)
    _tickets[t] = (user_id, now + TICKET_SECONDS)
    return t


def ticket_user(t):
    v = _tickets.get(t or "")
    return v[0] if v and v[1] > time.time() else None


def end_ticket(t):
    _tickets.pop(t or "", None)


# ---------- passkeys (WebAuthn) ----------
# The browser hands over the public key already as SPKI DER (getPublicKey()), so there's no CBOR to parse.
# ponytail: attestation "none": we don't check which maker built the authenticator, like most sites. Add it only for a fleet of known keys.
CHALLENGE_SECONDS = 5 * 60
PASSKEY_ALGS = (-7, -8, -257)   # ES256, Ed25519, RS256
_challenges = {}


def b64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def new_challenge(user_id=None):
    """One-time, short-lived. user_id ties an add-a-passkey challenge to whoever asked for it."""
    now = time.time()
    for k in [k for k, v in _challenges.items() if v[1] < now]:
        del _challenges[k]
    c = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    _challenges[c] = (user_id, now + CHALLENGE_SECONDS)
    return c


def passkey_origin(request):
    """(rp_id, origin) the browser must have signed for: this server's own host, as the browser reached it."""
    host = request.headers.get("host", "")
    return host.rsplit(":", 1)[0] if not host.endswith("]") else host, ("https://" if is_https(request) else "http://") + host


def _check(client_data, auth_data, kind, request, user_id=None):
    """Checks shared by adding and signing in. Returns (authenticator data bytes, sign count)."""
    bad = HTTPException(401, "That passkey didn't work. Try again.")
    try:
        cd, ad = json.loads(b64u(client_data)), b64u(auth_data)
    except Exception:
        raise bad
    rp_id, origin = passkey_origin(request)
    ch = _challenges.pop(cd.get("challenge", ""), None)   # used once, right or wrong
    if (cd.get("type") != kind or cd.get("origin") != origin or not ch or ch[1] < time.time() or ch[0] != user_id
            or len(ad) < 37 or not hmac.compare_digest(ad[:32], hashlib.sha256(rp_id.encode()).digest())
            or (ad[32] & 0x05) != 0x05):   # user present and verified (Face ID, fingerprint or PIN)
        raise bad
    return ad, int.from_bytes(ad[33:37], "big")


def passkey_new(request, user_id, cred_id, client_data, auth_data, public_key, alg):
    """Add-a-passkey: returns (credential id, public key DER, sign count) once everything checks out."""
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    ad, count = _check(client_data, auth_data, "webauthn.create", request, user_id)
    try:
        raw, der = b64u(cred_id), b64u(public_key)
        load_der_public_key(der)
    except Exception:
        raise HTTPException(422, "This device made a passkey the app can't read. Try another device.")
    n = int.from_bytes(ad[53:55], "big") if len(ad) >= 55 else -1
    if alg not in PASSKEY_ALGS or not (ad[32] & 0x40) or ad[55:55 + n] != raw:
        raise HTTPException(422, "This device made a passkey the app can't read. Try another device.")
    return cred_id, der, count


def passkey_ok(request, row, client_data, auth_data, signature):
    """Sign-in: the stored key must have signed exactly this. Returns the new sign count."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, padding
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    ad, count = _check(client_data, auth_data, "webauthn.get", request)
    data = ad + hashlib.sha256(b64u(client_data)).digest()
    key = load_der_public_key(row["public_key"])
    try:
        sig = b64u(signature)
        if row["alg"] == -7:
            key.verify(sig, data, ec.ECDSA(hashes.SHA256()))
        elif row["alg"] == -257:
            key.verify(sig, data, padding.PKCS1v15(), hashes.SHA256())
        else:
            key.verify(sig, data)
    except (InvalidSignature, ValueError, TypeError):
        raise HTTPException(401, "That passkey didn't work. Try again.")
    if count and count <= row["sign_count"]:   # a copied hardware key; phones and password managers always send 0
        raise HTTPException(401, "That passkey didn't work. Try again.")
    return count
