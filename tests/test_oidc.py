"""Signing in through your own identity provider (OpenID Connect). A fake provider stands in for
Authentik or Pocket ID: it publishes its settings and keys, hands out codes and signs ID tokens."""
import base64
import hashlib
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from joserfc import jwt
from joserfc.jwk import RSAKey

from app import auth, db, oidc
from conftest import PASSWORD

ISSUER = "https://id.example.com"
KEY = RSAKey.generate_key(2048, parameters={"kid": "k1"}, private=True)
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "k1"}, private=True)


class Provider:
    def __init__(self):
        self.sub, self.email, self.patch, self.key, self.codes, self.token_calls = "person-1", "pat@example.com", {}, KEY, {}, []

    def fetch(self, url, form=None, headers=None):
        if url == ISSUER + "/.well-known/openid-configuration":
            return {"issuer": ISSUER, "authorization_endpoint": ISSUER + "/authorize", "token_endpoint": ISSUER + "/token",
                    "jwks_uri": ISSUER + "/jwks", "id_token_signing_alg_values_supported": ["RS256"]}
        if url == ISSUER + "/jwks":
            return {"keys": [KEY.as_dict(private=False)]}
        if url == ISSUER + "/token":
            self.token_calls.append((form, headers))
            c = self.codes.pop(form.get("code"), None)
            # the code works once, for the same redirect address, and only with the verifier behind the challenge (PKCE)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            if not c or c["redirect_uri"] != form["redirect_uri"] or c["challenge"] != challenge:
                raise oidc.OidcError("provider")
            now = int(time.time())
            claims = {"iss": ISSUER, "sub": self.sub, "aud": "budget", "exp": now + 300, "iat": now, "nonce": c["nonce"], "email": self.email}
            claims.update(self.patch)
            return {"access_token": "at", "token_type": "Bearer", "id_token": jwt.encode({"alg": "RS256", "kid": "k1"}, claims, self.key)}
        raise AssertionError(url)

    def sign_in(self, url):
        """The person signs in at the provider, which sends them back with a code."""
        assert url.startswith(ISSUER + "/authorize?")
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert q["code_challenge_method"] == "S256" and q["client_id"] == "budget" and "openid" in q["scope"].split()
        code = secrets.token_hex(8)
        self.codes[code] = {"nonce": q["nonce"], "redirect_uri": q["redirect_uri"], "challenge": q["code_challenge"]}
        return {"state": q["state"], "code": code}


@pytest.fixture
def idp(monkeypatch):
    p = Provider()
    monkeypatch.setattr(oidc, "ISSUER", ISSUER)
    monkeypatch.setattr(oidc, "CLIENT_ID", "budget")
    monkeypatch.setattr(oidc, "CLIENT_SECRET", "s3cret")
    monkeypatch.setattr(oidc, "NAME", "Pocket ID")
    monkeypatch.setattr(oidc, "APP_URL", "http://localhost")
    monkeypatch.setattr(oidc, "_pending", {})
    monkeypatch.setattr(oidc, "_meta", {"at": 0, "doc": None, "keys": None})
    monkeypatch.setattr(oidc, "_fetch", p.fetch)
    return p


def _link(client, idp):
    r = client.post("/api/me/oidc/start", json={"password": PASSWORD})
    assert r.status_code == 200, r.text
    r = client.get("/api/oidc/callback", params=idp.sign_in(r.json()["url"]), follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def _sso(client, idp):
    """Press "Sign in with Pocket ID", sign in there, come back. Returns where the app sent the browser."""
    r = client.get("/api/oidc/start", follow_redirects=False)
    assert r.status_code == 303, r.text
    r = client.get("/api/oidc/callback", params=idp.sign_in(r.headers["location"]), follow_redirects=False)
    assert r.status_code == 303, r.text
    return r.headers["location"]


def test_off_unless_set_up(client):
    assert client.get("/api/session").json()["sso"] is None
    assert client.get("/api/oidc/start", follow_redirects=False).status_code == 404
    assert client.get("/api/me/oidc").status_code == 404


def test_link_once_then_sign_in_with_the_provider_alone(client, idp):
    assert client.get("/api/session").json()["sso"] == "Pocket ID"
    assert client.get("/api/me/oidc").json() == {"name": "Pocket ID", "linked": None}
    assert _link(client, idp) == "/#signin-linked"
    linked = client.get("/api/me/oidc").json()["linked"]
    assert linked["label"] == "pat@example.com"
    client.post("/api/logout", json={})
    assert client.get("/api/session").json()["user"] is None
    assert _sso(client, idp) == "/"
    assert client.get("/api/session").json()["user"]["username"] == "admin"
    assert client.get("/api/me/oidc").json()["linked"]["used_at"]
    # the secret went in the Authorization header, not the form
    form, headers = idp.token_calls[-1]
    assert headers["Authorization"].startswith("Basic ") and "client_secret" not in form


def test_linking_needs_the_password(client, idp):
    r = client.post("/api/me/oidc/start", json={"password": "not it at all"})
    assert r.status_code == 403
    assert client.get("/api/me/oidc").json()["linked"] is None


def test_someone_not_linked_gets_no_way_in(client, idp):
    client.post("/api/logout", json={})
    assert _sso(client, idp) == "/#signin-error=unlinked"
    assert client.get("/api/session").json()["user"] is None


def test_never_matched_by_email(client, idp):
    """A provider account with the same email but another subject is someone else."""
    _link(client, idp)
    client.post("/api/logout", json={})
    idp.sub = "someone-else"
    assert _sso(client, idp) == "/#signin-error=unlinked"
    assert client.get("/api/session").json()["user"] is None


def test_the_way_back_comes_from_app_url_not_the_headers(client, idp):
    _link(client, idp)
    client.post("/api/logout", json={})
    fake = {"host": "evil.example", "x-forwarded-host": "evil.example", "x-forwarded-proto": "https", "forwarded": "host=evil.example"}
    r = client.get("/api/oidc/start", headers=fake, follow_redirects=False)
    q = parse_qs(urlsplit(r.headers["location"]).query)
    assert q["redirect_uri"] == ["http://localhost/api/oidc/callback"]
    assert "evil" not in r.headers["location"]
    r = client.get("/api/oidc/callback", params=idp.sign_in(r.headers["location"]), follow_redirects=False)
    assert r.headers["location"] == "/"
    assert idp.token_calls[-1][0]["redirect_uri"] == "http://localhost/api/oidc/callback"


@pytest.mark.parametrize("patch", [{"aud": "another-app"}, {"iss": "https://evil.example.com"}, {"nonce": "replayed"},
                                   {"exp": int(time.time()) - 600}, "wrong key"])
def test_a_bad_id_token_is_refused_and_counted(client, idp, patch):
    _link(client, idp)
    client.post("/api/logout", json={})
    if patch == "wrong key":
        idp.key = OTHER_KEY
    else:
        idp.patch = patch
    assert _sso(client, idp) == "/#signin-error=provider"
    assert client.get("/api/session").json()["user"] is None
    c = db.connect()
    assert c.execute("SELECT COUNT(*) FROM login_events WHERE username = '(single sign-on)' AND result = 0").fetchone()[0] == 1
    c.close()


def test_a_sign_in_finishes_once_and_only_in_the_browser_that_started_it(client, idp):
    _link(client, idp)
    client.post("/api/logout", json={})
    r = client.get("/api/oidc/start", follow_redirects=False)
    back = idp.sign_in(r.headers["location"])
    client.cookies.delete(oidc.COOKIE, path="/api/oidc")   # another browser: no cookie from the start
    r = client.get("/api/oidc/callback", params=back, follow_redirects=False)
    assert r.headers["location"] == "/#signin-error=expired"
    assert client.get("/api/session").json()["user"] is None
    # and the same answer can't be used again, even with the cookie back
    r = client.get("/api/oidc/start", follow_redirects=False)
    client.get("/api/oidc/callback", params=idp.sign_in(r.headers["location"]), follow_redirects=False)
    client.post("/api/logout", json={})
    assert client.get("/api/oidc/callback", params=back, follow_redirects=False).headers["location"] == "/#signin-error=expired"


def test_canceled_at_the_provider(client, idp):
    r = client.get("/api/oidc/start", follow_redirects=False)
    state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
    r = client.get("/api/oidc/callback", params={"state": state, "error": "access_denied"}, follow_redirects=False)
    assert r.headers["location"] == "/#signin-error=denied"


def test_two_step_still_asks_for_its_code(client, idp):
    _link(client, idp)
    secret = client.post("/api/me/two-step/start", json={"password": PASSWORD}).json()["secret"]
    assert client.post("/api/me/two-step/confirm", json={"code": auth.totp_now(secret)}).status_code == 200
    client.post("/api/logout", json={})
    where = _sso(client, idp)
    assert where.startswith("/#two-step=")
    assert client.get("/api/session").json()["user"] is None
    r = client.post("/api/login/code", json={"ticket": where.split("=", 1)[1], "code": auth.totp_now(secret, at=time.time() + 30)})
    assert r.status_code == 200, r.text
    assert client.get("/api/session").json()["user"]["username"] == "admin"


def test_one_provider_account_opens_one_budget_account(client, idp):
    _link(client, idp)
    assert client.post("/api/admin/users", json={"username": "sam", "household": "Home", "password": PASSWORD}).status_code == 201
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": "sam", "password": PASSWORD}).status_code == 200
    assert _link(client, idp) == "/#signin-error=taken"
    assert client.get("/api/me/oidc").json()["linked"] is None


def test_unlink(client, idp):
    _link(client, idp)
    assert client.delete("/api/me/oidc", headers={"content-type": "application/json"}).json()["linked"] is None
    client.post("/api/logout", json={})
    assert _sso(client, idp) == "/#signin-error=unlinked"


def test_a_provider_that_names_another_issuer_is_refused(client, idp, monkeypatch):
    real = idp.fetch
    monkeypatch.setattr(oidc, "_fetch", lambda url, *a, **k: {**real(url, *a, **k), "issuer": "https://evil.example.com"} if url.endswith("openid-configuration") else real(url, *a, **k))
    assert client.get("/api/oidc/start", follow_redirects=False).headers["location"] == "/#signin-error=provider"


def test_settings_are_checked_at_start(monkeypatch):
    monkeypatch.setattr(oidc, "CLIENT_ID", "budget")
    monkeypatch.setattr(oidc, "APP_URL", "https://budget.example.com")
    monkeypatch.setattr(oidc, "ISSUER", ISSUER)
    oidc.check_config("password")
    with pytest.raises(RuntimeError, match="AUTH_MODE=password"):
        oidc.check_config("cloudflare")
    monkeypatch.setattr(oidc, "ISSUER", "http://id.example.com")
    with pytest.raises(RuntimeError, match="https"):
        oidc.check_config("password")
    monkeypatch.setattr(oidc, "ISSUER", ISSUER)
    for url in ("", "http://192.168.1.104:8080"):
        monkeypatch.setattr(oidc, "APP_URL", url)
        with pytest.raises(RuntimeError, match="APP_URL"):
            oidc.check_config("password")
    monkeypatch.setattr(oidc, "APP_URL", "http://localhost:8080")   # trying it out on your own computer is fine
    oidc.check_config("password")
    monkeypatch.setattr(oidc, "ISSUER", "")
    monkeypatch.setattr(oidc, "CLIENT_ID", "")
    oidc.check_config("cloudflare")   # not set up: nothing to check


def test_the_demo_blocks_provider_sign_in():
    from app import demo
    assert demo.blocked("/api/oidc/start") and demo.blocked("/api/oidc/callback")
    assert demo.blocked("/api/me/oidc") and demo.blocked("/api/me/oidc/start")
