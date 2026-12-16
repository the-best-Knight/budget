"""Email through the mail account of whoever runs this copy of the app (plain SMTP: Gmail or
iCloud with an app password, Fastmail, or a sending service). Nothing is sent, and nothing about
email shows in the app, until they set it up. There is no relay or service run by anyone else.

An admin sets it up in Settings (saved in the encrypted database), or whoever runs the server
puts it in the environment (.env), which then wins:
  SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, SMTP_FROM (defaults to SMTP_USER),
  SMTP_SECURITY (starttls, ssl or none), and APP_URL, the address people open the app at,
  used in password reset links. Links never use the address a request claims to come from.
"""
import ipaddress
import logging
import os
import smtplib
import socket
import ssl
import threading
from email.message import EmailMessage

log = logging.getLogger("budget.mail")


# Mail services people already have. Each needs an "app password" from the account's security
# settings (a normal password won't work, and an app password can be revoked on its own).
PROVIDERS = {
    "gmail": ("smtp.gmail.com", 587, "starttls"),
    "icloud": ("smtp.mail.me.com", 587, "starttls"),
    "yahoo": ("smtp.mail.yahoo.com", 465, "ssl"),
}
_saved = {}   # what an admin saved in the app: SMTP_HOST, SMTP_USER, ... (loaded at start and on save)


def source():
    """'env' when the server's environment sets email, 'app' when an admin did, else None."""
    if os.environ.get("SMTP_HOST", "").strip():
        return "env"
    return "app" if _saved.get("SMTP_HOST") else None


def _env(k, d=""):
    """One email setting: from the environment when it sets email, otherwise what an admin saved.
    APP_URL can come from either."""
    if k == "APP_URL":
        v = os.environ.get("APP_URL", "").strip() or str(_saved.get("APP_URL", "")).strip()
    else:
        v = os.environ.get(k, "") if source() == "env" else _saved.get(k, "")
        if k != "SMTP_PASSWORD":
            v = str(v).strip()
    return v or d


def load(conn):
    """Read what an admin saved (from the server_settings table)."""
    global _saved
    _saved = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM server_settings WHERE key LIKE 'SMTP_%' OR key = 'APP_URL'")}


def enabled():
    return bool(_env("SMTP_HOST") and (_env("SMTP_FROM") or _env("SMTP_USER")))


def app_url():
    return _env("APP_URL").rstrip("/")


def reset_ready():
    """Password reset needs both a way to send and a fixed address for the link."""
    return enabled() and app_url().startswith(("https://", "http://"))


_TAILNET = ipaddress.ip_network("100.64.0.0/10")   # Tailscale and other carrier-grade NAT ranges


def nearby(host):
    """True when every address the mail server's name points to is on this machine, the home
    network or a tailnet. Only then may mail go without encryption."""
    try:
        addrs = {i[4][0].split("%")[0] for i in socket.getaddrinfo(host, None)}
    except (OSError, UnicodeError):
        return False
    try:
        ips = [ipaddress.ip_address(a) for a in addrs]
    except ValueError:
        return False
    return bool(ips) and all(ip.is_loopback or ip.is_private or ip in _TAILNET for ip in ips)


def security_problem(host, sec):
    """Why these settings may not send, in plain words, or None."""
    if sec not in ("starttls", "ssl", "none"):
        return "SMTP_SECURITY has to be starttls, ssl or none."
    if sec == "none" and not nearby(host):
        return ("Sending without encryption only works with a mail server on this machine or your home network. "
                "Use STARTTLS (usually port 587) or SSL (usually port 465).")
    return None


def tls_context():
    """Certificate and hostname checks stay on: a mail server has to prove who it is."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def _deliver(msg):
    host, port, sec = _env("SMTP_HOST"), int(_env("SMTP_PORT", "587") or 587), _env("SMTP_SECURITY", "starttls").lower()
    problem = security_problem(host, sec)
    if problem:
        raise RuntimeError(problem)
    ctx = tls_context()
    smtp = smtplib.SMTP_SSL(host, port, timeout=15, context=ctx) if sec == "ssl" else smtplib.SMTP(host, port, timeout=15)
    with smtp:
        if sec == "starttls":
            smtp.starttls(context=ctx)
        if _env("SMTP_USER"):
            smtp.login(_env("SMTP_USER"), _env("SMTP_PASSWORD"))
        smtp.send_message(msg)


def try_settings(settings, to):
    """Send a test with settings that aren't saved yet. Raises if the mail server refuses."""
    global _saved
    old = _saved
    _saved = settings
    try:
        send(to, "Your budget app can send email", "Email from your budget app works. Password reset links and security alerts will come from this address.", wait=True)
    finally:
        _saved = old


def send(to, subject, body, wait=False):
    """Send a plain-text email. In the background unless wait=True (then errors raise)."""
    if not enabled() or not to:
        return False
    msg = EmailMessage()
    msg["From"] = _env("SMTP_FROM") or _env("SMTP_USER")
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if wait:
        _deliver(msg)
        return True

    def go():
        try:
            _deliver(msg)
        except Exception as e:   # a mail problem must never break a sign-in
            log.warning("Email to %s failed: %s", to, e.__class__.__name__)
    threading.Thread(target=go, daemon=True).start()
    return True
