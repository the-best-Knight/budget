"""Mail goes encrypted, with certificate checks, unless the mail server is on this machine or
the home network. Unknown security settings never fall back to plain text."""
import socket
import ssl

import pytest

from app import mail

H = {"Content-Type": "application/json"}


def _resolves_to(monkeypatch, *addrs):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [(socket.AF_INET, 1, 6, "", (a, 0)) for a in addrs])


@pytest.mark.parametrize("addr", ["127.0.0.1", "192.168.1.20", "10.0.0.5", "172.20.0.3", "100.101.102.103", "::1", "fd00::5"])
def test_plain_text_is_fine_nearby(monkeypatch, addr):
    _resolves_to(monkeypatch, addr)
    assert mail.security_problem("mail.home", "none") is None


@pytest.mark.parametrize("addrs", [("8.8.8.8",), ("192.168.1.20", "8.8.8.8"), ("2001:4860:4860::8888",)])
def test_plain_text_is_refused_to_the_internet(monkeypatch, addrs):
    _resolves_to(monkeypatch, *addrs)
    assert "without encryption" in mail.security_problem("smtp.example.com", "none")


def test_an_unknown_name_is_refused(monkeypatch):
    def fail(*a, **k):
        raise socket.gaierror("no such host")
    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert mail.security_problem("nowhere.invalid", "none")


def test_unknown_settings_never_mean_plain_text():
    assert "starttls, ssl or none" in mail.security_problem("smtp.example.com", "tls")
    assert mail.security_problem("smtp.example.com", "starttls") is None


def test_certificate_checks_stay_on():
    ctx = mail.tls_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname and ctx.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_delivery_refuses_plain_text_to_the_internet(monkeypatch):
    _resolves_to(monkeypatch, "8.8.8.8")
    monkeypatch.setattr(mail, "_saved", {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": "25", "SMTP_SECURITY": "none"})
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setattr(mail.smtplib, "SMTP", lambda *a, **k: pytest.fail("connected without encryption"))
    with pytest.raises(RuntimeError, match="without encryption"):
        mail._deliver(mail.EmailMessage())


def test_settings_refuse_plain_text_to_the_internet(client, monkeypatch):
    _resolves_to(monkeypatch, "8.8.8.8")
    r = client.put("/api/admin/email", json={"provider": "other", "address": "me@example.com", "password": "app password here",
                                             "host": "smtp.example.com", "port": 25, "security": "none"})
    assert r.status_code == 422 and "without encryption" in r.json()["detail"]


def test_settings_allow_plain_text_to_a_home_mail_server(client, monkeypatch):
    _resolves_to(monkeypatch, "192.168.1.20")
    monkeypatch.setattr(mail, "_deliver", lambda msg: None)
    r = client.put("/api/admin/email", json={"provider": "other", "address": "me@example.com", "password": "app password here",
                                             "host": "mail.home", "port": 25, "security": "none"})
    assert r.status_code == 200
