"""Every response carries the full set of security headers: the page, an API answer, a static
file, a refused write and a missing page alike."""
import pytest

EXPECTED = {
    "content-security-policy": "default-src 'none'",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=()",
}


def _check(r):
    for name, part in EXPECTED.items():
        assert part in r.headers.get(name, ""), f"{name} missing on {r.request.method} {r.request.url.path} ({r.status_code})"
    pp = r.headers["permissions-policy"]
    assert "publickey-credentials-get=(self)" in pp and "publickey-credentials-create=(self)" in pp   # passkeys still work


@pytest.mark.parametrize("path", ["/", "/api/session", "/static/app.css", "/no-such-page"])
def test_headers_on_reads(anon, path):
    _check(anon.get(path))


def test_headers_on_a_signed_in_api_route(client):
    _check(client.get("/api/session"))


def test_headers_on_refused_writes(client):
    _check(client.post("/api/logout", content="x", headers={"Content-Type": "text/plain"}))            # 415
    _check(client.post("/api/logout", json={}, headers={"Origin": "https://evil.example"}))          # 403


def test_hsts_only_over_https(anon):
    assert "strict-transport-security" not in anon.get("/").headers
    assert anon.get("/", headers={"X-Forwarded-Proto": "https"}).headers["strict-transport-security"].startswith("max-age=")
