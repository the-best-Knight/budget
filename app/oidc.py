"""Sign in through your own identity provider with OpenID Connect: Authentik, Authelia, Keycloak,
Pocket ID, Google and the like. Off unless OIDC_ISSUER is set, and only with AUTH_MODE=password.

  OIDC_ISSUER         the provider's issuer address, exactly as its settings show it (https://...)
  OIDC_CLIENT_ID      the client id the provider gave this app
  OIDC_CLIENT_SECRET  its secret (or OIDC_CLIENT_SECRET_FILE). Leave it out for a public client.
  OIDC_NAME           the button's label, like "Authentik" (optional)
  APP_URL             the address people open the app at. Register APP_URL/api/oidc/callback
                      at the provider as the redirect address.

What it trusts, and what it doesn't:
- The way back is built from APP_URL alone, never from the Host or X-Forwarded-* headers, so a
  proxy or a faked header can't send someone's sign-in code anywhere else.
- Each sign-in carries a state, a nonce and PKCE, kept here in memory for ten minutes and tied by
  a cookie to the browser that started it, so nobody can finish a sign-in someone else started.
- The ID token's signature is checked against the provider's published keys (asymmetric keys
  only, never "none" or a shared secret), then its issuer, audience, expiry and nonce (Authlib).
- An account is found by the provider's own id for the person (issuer + subject), which its owner
  links once in Settings after typing their password. Never by email: some providers let people
  type any email they like.
"""
import base64
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from authlib.common.security import generate_token
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from authlib.oidc.core import CodeIDToken
from joserfc import jwt
from joserfc.errors import InvalidKeyIdError, JoseError
from joserfc.jwk import KeySet

ISSUER = os.environ.get("OIDC_ISSUER", "").strip()
CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("OIDC_CLIENT_SECRET", "")
NAME = " ".join(os.environ.get("OIDC_NAME", "").split())[:40] or "single sign-on"
APP_URL = os.environ.get("APP_URL", "").strip().rstrip("/")

COOKIE = "budget_oidc"
STATE_SECONDS = 10 * 60
MAX_PENDING = 500            # sign-ins started and not finished; the oldest go first
CACHE_SECONDS = 3600         # how long the provider's settings and keys are kept
ALGS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")

_pending = {}                # state -> {nonce, verifier, browser, link_user, until}
_meta = {"at": 0, "doc": None, "keys": None}


class OidcError(Exception):
    """Why a sign-in didn't work, as one word the page turns into a sentence: expired, provider, denied."""


def enabled():
    return bool(ISSUER)


def _local(url):
    return urllib.parse.urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")


def check_config(mode):
    if not (ISSUER or CLIENT_ID):
        return
    if mode != "password":
        raise RuntimeError("OIDC_ISSUER works with AUTH_MODE=password only. Cloudflare Access already signs people in.")
    if not ISSUER.startswith("https://"):
        raise RuntimeError("OIDC_ISSUER must start with https://")
    if not CLIENT_ID:
        raise RuntimeError("OIDC_ISSUER needs OIDC_CLIENT_ID too.")
    if not APP_URL or not (APP_URL.startswith("https://") or (APP_URL.startswith("http://") and _local(APP_URL))):
        raise RuntimeError("Sign-in with OIDC_ISSUER needs APP_URL, the https address people open the app at. "
                           "The provider sends people back to APP_URL/api/oidc/callback.")


def redirect_uri():
    return APP_URL + "/api/oidc/callback"


def secure_cookie():
    return APP_URL.startswith("https://")


# ---------- talking to the provider ----------
def _fetch(url, form=None, headers=None):
    """GET (or POST a form) and read JSON. https only; a provider's answer is capped at 1 MB."""
    if not url.startswith("https://"):
        raise OidcError("provider")
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode() if form else None,
                                 headers={"Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:   # nosec B310 - https only, checked just above
            return json.loads(r.read(1_000_000))
    except (urllib.error.URLError, OSError, ValueError):
        raise OidcError("provider")


def discovery(refresh=False):
    """The provider's published settings, checked: it must name the same issuer, and every address must be https."""
    if refresh or _meta["doc"] is None or time.time() - _meta["at"] > CACHE_SECONDS:
        doc = _fetch(ISSUER.rstrip("/") + "/.well-known/openid-configuration")
        if (not isinstance(doc, dict) or str(doc.get("issuer", "")).rstrip("/") != ISSUER.rstrip("/")
                or not all(str(doc.get(k, "")).startswith("https://") for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"))):
            raise OidcError("provider")
        _meta.update(at=time.time(), doc=doc, keys=None)
    return _meta["doc"]


def _keys(meta, refresh=False):
    if refresh or _meta["keys"] is None:
        try:
            _meta["keys"] = KeySet.import_key_set(_fetch(meta["jwks_uri"]))
        except (JoseError, ValueError, TypeError, KeyError):
            raise OidcError("provider")
    return _meta["keys"]


def _sweep():
    now = time.time()
    for k in [k for k, v in _pending.items() if v["until"] < now]:
        del _pending[k]
    while len(_pending) >= MAX_PENDING:
        del _pending[next(iter(_pending))]


def begin(link_user=None):
    """Where to send the browser, and the value for its cookie. link_user: linking to someone already signed in."""
    meta = discovery()
    state, nonce, verifier, browser = (generate_token(43) for _ in range(4))
    _sweep()
    _pending[state] = {"nonce": nonce, "verifier": verifier, "browser": browser, "link_user": link_user, "until": time.time() + STATE_SECONDS}
    q = {"response_type": "code", "client_id": CLIENT_ID, "redirect_uri": redirect_uri(), "scope": "openid email profile",
         "state": state, "nonce": nonce, "code_challenge": create_s256_code_challenge(verifier), "code_challenge_method": "S256"}
    ep = meta["authorization_endpoint"]
    return ep + ("&" if "?" in ep else "?") + urllib.parse.urlencode(q), browser


def _token(meta, code, verifier):
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(), "code_verifier": verifier}
    headers = {}
    methods = meta.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    if CLIENT_SECRET and "client_secret_basic" in methods:
        pair = urllib.parse.quote(CLIENT_ID, safe="") + ":" + urllib.parse.quote(CLIENT_SECRET, safe="")   # RFC 6749 2.3.1
        headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    else:
        form["client_id"] = CLIENT_ID
        if CLIENT_SECRET:
            form["client_secret"] = CLIENT_SECRET
    tok = _fetch(meta["token_endpoint"], form, headers)
    if not isinstance(tok, dict) or not isinstance(tok.get("id_token"), str):
        raise OidcError("provider")
    return tok


def verify_id_token(token, meta, nonce, access_token=None):
    algs = [a for a in (meta.get("id_token_signing_alg_values_supported") or ["RS256"]) if a in ALGS]
    try:
        try:
            t = jwt.decode(token, _keys(meta), algorithms=algs)
        except InvalidKeyIdError:   # the provider changed keys since we last asked
            t = jwt.decode(token, _keys(meta, refresh=True), algorithms=algs)
        claims = CodeIDToken(t.claims, t.header,
                             options={"iss": {"essential": True, "value": meta["issuer"]}, "aud": {"essential": True, "value": CLIENT_ID}},
                             params={"nonce": nonce, "client_id": CLIENT_ID, "access_token": access_token})
        claims.validate(leeway=60)
    except (JoseError, ValueError, TypeError):
        raise OidcError("provider")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise OidcError("provider")
    return dict(claims)


def finish(state, code, browser):
    """Back from the provider: returns (issuer, subject, label, link_user) once everything checks out."""
    p = _pending.pop(state or "", None)   # used once, right or wrong
    if not p or p["until"] < time.time() or not hmac.compare_digest(p["browser"], browser or ""):
        raise OidcError("expired")
    if not code:
        raise OidcError("denied")
    meta = discovery()
    tok = _token(meta, code, p["verifier"])
    claims = verify_id_token(tok["id_token"], meta, p["nonce"], tok.get("access_token"))
    label = next((str(claims[k]) for k in ("email", "preferred_username", "name") if isinstance(claims.get(k), str) and claims[k]), "")
    return meta["issuer"], claims["sub"], label[:120], p["link_user"]
