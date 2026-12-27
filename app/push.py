"""Web push: sending an alert to a phone or browser through its maker's push service (Apple, Google, Mozilla
or Microsoft). The words are encrypted for that one device (RFC 8291), so the service passes them on without
being able to read them. It does see this server's internet address, which device to reach, and when."""
import base64
import json
import os
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# A browser hands the page an address to send to, so only the real services are allowed. Without this,
# someone signed in could make the server call any address, on the home network too.
HOSTS = ("fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com")
HOST_ENDINGS = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
CONTACT = "https://github.com/the-best-Knight/budget"   # who to contact about these messages: the project, never this server's address
KEEP_SECONDS = 12 * 3600   # how long the service holds an alert for a phone that's off
SENT, RETRY, GONE = "sent", "retry", "gone"


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def allowed(endpoint):
    try:
        u = urlsplit(endpoint)
        return (u.scheme == "https" and u.port is None and u.username is None
                and (u.hostname in HOSTS or (u.hostname or "").endswith(HOST_ENDINGS)))
    except ValueError:
        return False


def good_keys(p256dh, auth):
    """The device's own public key and secret are the right shape."""
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _unb64(p256dh))
        return len(_unb64(auth)) == 16
    except ValueError:
        return False


def new_key():
    """This server's signing key, as text to keep in the database."""
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def _load(pem):
    return serialization.load_pem_private_key(pem.encode(), None)


def _point(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key(pem):
    return _b64(_point(_load(pem)))


def encrypt(data, p256dh, auth, key=None, salt=None):
    """RFC 8291. key and salt are fresh every time; only the test sets them."""
    theirs, key, salt = _unb64(p256dh), key or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)

    def derive(salt, info, length, secret):
        return HKDF(hashes.SHA256(), length, salt, info).derive(secret)
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = derive(_unb64(auth), b"WebPush: info\0" + theirs + _point(key), 32, shared)
    body = AESGCM(derive(salt, b"Content-Encoding: aes128gcm\0", 16, secret)).encrypt(
        derive(salt, b"Content-Encoding: nonce\0", 12, secret), data + b"\x02", None)
    return salt + struct.pack("!IB", 4096, 65) + _point(key) + body


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def send(pem, device, message):
    """SENT, GONE (that device turned alerts off, so forget it) or RETRY (try again later)."""
    if not allowed(device["endpoint"]):
        return GONE
    host = urlsplit(device["endpoint"]).hostname
    token = jwt.encode({"aud": f"https://{host}", "exp": int(time.time()) + 3600, "sub": CONTACT}, pem, algorithm="ES256")
    req = urllib.request.Request(device["endpoint"], data=encrypt(json.dumps(message).encode(), device["p256dh"], device["auth"]), method="POST", headers={
        "Authorization": f"vapid t={token}, k={public_key(pem)}", "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream", "TTL": str(KEEP_SECONDS), "Urgency": "normal"})
    try:
        with _open(req, timeout=10):   # nosec B310 - https to a known push service, checked just above
            return SENT
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return GONE
        print(f"phone alert: {host} answered {e.code}", flush=True)
        return RETRY
    except TimeoutError:
        return SENT   # it may have gone through; twice is worse than a rare miss
    except OSError as e:
        print(f"phone alert: couldn't reach {host} ({type(e).__name__})", flush=True)
        return RETRY
