"""Which address a sign-in is recorded from. Only a trusted proxy may say who the visitor is."""
import pytest
from fastapi.testclient import TestClient

from app import auth, main
from conftest import PASSWORD


class FakeRequest:
    def __init__(self, peer, cf=None):
        self.client = type("C", (), {"host": peer})()
        self.headers = {"cf-connecting-ip": cf} if cf is not None else {}


@pytest.fixture
def proxies(monkeypatch):
    def use(text, mode="password"):
        monkeypatch.setattr(auth, "TRUSTED_PROXIES", auth._proxies(text))
        monkeypatch.setattr(auth, "MODE", mode)
    return use


def test_by_default_nobody_can_claim_another_address(proxies):
    proxies("")
    assert auth.client_ip(FakeRequest("192.168.1.30", cf="203.0.113.7")) == "192.168.1.30"   # a device on the LAN
    assert auth.client_ip(FakeRequest("127.0.0.1", cf="203.0.113.7")) == "127.0.0.1"


def test_a_listed_proxy_passes_on_the_visitor(proxies):
    proxies("172.18.0.0/16")
    assert auth.client_ip(FakeRequest("172.18.0.5", cf="203.0.113.7")) == "203.0.113.7"   # the tunnel
    assert auth.client_ip(FakeRequest("192.168.1.30", cf="203.0.113.7")) == "192.168.1.30"   # not the tunnel
    assert auth.client_ip(FakeRequest("172.18.0.5")) == "172.18.0.5"                         # no header


def test_a_header_that_isnt_an_address_is_ignored(proxies):
    proxies("172.18.0.0/16")
    assert auth.client_ip(FakeRequest("172.18.0.5", cf="not-an-ip; DROP")) == "172.18.0.5"
    assert auth.client_ip(FakeRequest("172.18.0.5", cf=" 2001:db8::1 ")) == "2001:db8::1"


def test_cloudflare_mode_trusts_the_tunnel_without_a_list(proxies):
    proxies("", mode="cloudflare")   # every request there already carries a signed Cloudflare token
    assert auth.client_ip(FakeRequest("172.18.0.5", cf="203.0.113.7")) == "203.0.113.7"
    assert auth.client_ip(FakeRequest("8.8.8.8", cf="198.51.100.1")) == "8.8.8.8"   # a public address: no


def test_a_typo_in_the_setting_stops_the_app():
    with pytest.raises(RuntimeError, match="TRUSTED_PROXIES"):
        auth._proxies("172.18.0.0/16, 10.0.0.300")
    assert auth._proxies(" 10.0.0.5 , 172.18.0.0/16 ") == auth._proxies("10.0.0.5,172.18.0.0/16")


def test_faking_the_header_no_longer_dodges_the_device_limit(client, monkeypatch):
    """A device on the LAN used to count each guess as a new device by changing the header."""
    monkeypatch.setattr(auth, "TRUSTED_PROXIES", [], raising=False)
    lan = TestClient(main.app, base_url="http://localhost", client=("192.168.1.30", 50000))
    for i in range(auth.IP_MAX):
        lan.post("/api/login", json={"username": f"nobody{i}", "password": "x" * 12},
                 headers={"cf-connecting-ip": f"8.8.4.{i}"})
    r = lan.post("/api/login", json={"username": "admin", "password": PASSWORD}, headers={"cf-connecting-ip": "1.1.1.1"})
    assert r.status_code == 429 and "device" in r.json()["detail"]
    signins = client.get("/api/me/signins").json()["signins"]   # the admin, still signed in on its own client
    assert not any(s["ip"].startswith("8.8.4.") for s in signins)
