"""Who is asking. Identity comes only from Cloudflare Access; there is no password system here.

Production: set CF_ACCESS_TEAM_DOMAIN (https://<team>.cloudflareaccess.com) and CF_ACCESS_AUD
(the application's AUD tag). Every request must carry a valid Cf-Access-Jwt-Assertion header.

Local development: set DEV_USER=<email> instead. It is only honored for requests whose Host is
localhost or 127.0.0.1, and the app refuses to start if both modes are configured.
"""
import os

import jwt
from fastapi import HTTPException, Request

TEAM = os.environ.get("CF_ACCESS_TEAM_DOMAIN", "").rstrip("/")
AUD = os.environ.get("CF_ACCESS_AUD", "")
DEV_USER = os.environ.get("DEV_USER", "").strip().lower()
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}

_jwks = None


def check_config():
    if DEV_USER and (TEAM or AUD):
        raise RuntimeError("DEV_USER is set together with Cloudflare Access settings. Pick one.")
    if not DEV_USER and not (TEAM and AUD):
        raise RuntimeError("Set CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUD (or DEV_USER for local testing).")
    if TEAM and not TEAM.startswith("https://"):
        raise RuntimeError("CF_ACCESS_TEAM_DOMAIN must start with https://")


def _jwk_client():
    global _jwks
    if _jwks is None:
        # Caches Cloudflare's signing keys and refetches when it sees a new key id.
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


def current_email(request: Request):
    if DEV_USER:
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
        if host not in LOCAL_HOSTS:
            raise HTTPException(403, "Dev login only works on localhost.")
        return DEV_USER
    token = request.headers.get("cf-access-jwt-assertion")
    if not token:
        raise HTTPException(401, "Missing Cloudflare Access token.")
    try:
        return verify_token(token)
    except (jwt.PyJWTError, jwt.PyJWKClientError):
        raise HTTPException(401, "Cloudflare Access token is not valid.")
