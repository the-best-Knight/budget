"""Email through the mail account of whoever runs this copy of the app (plain SMTP: Gmail or
iCloud with an app password, Fastmail, or a sending service). Nothing is sent, and nothing about
email shows in the app, until they set it up. There is no relay or service run by anyone else.

An admin sets it up in Settings (saved in the encrypted database), or whoever runs the server
puts it in the environment (.env), which then wins:
  SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, SMTP_FROM (defaults to SMTP_USER),
  SMTP_SECURITY (starttls, ssl or none), and APP_URL, the address people open the app at,
  used in password reset links. Links never use the address a request claims to come from.
"""
import html
import ipaddress
import logging
import os
import smtplib
import socket
import ssl
import threading
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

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


SENDER = "Budget App"   # the name an inbox shows; an SMTP_FROM like "Our money <me@example.com>" keeps its own
WHY_ALERT = "You got this because it's about the security of your budget account."
WHY_TEST = "You got this because someone running your budget app asked for a test email."

# The app's own look: graphite cards and the green accent. Every color is inline, because some mail
# apps drop <style>. The ones that keep it get the dark colors from the media query.
_DARK = {"bg": "background:#212124", "card": "background:#28282c", "ink": "color:#f5f5f7", "ink2": "color:#d0d0d6",
         "muted": "color:#a2a2aa", "mark": "background:#4bbf8a", "on": "color:#0a0c10", "link": "color:#4bbf8a", "line": "border-color:#45454b"}
_CSS = "@media (prefers-color-scheme:dark){" + "".join(f".b-{k}{{{v}!important}}" for k, v in _DARK.items()) + "}"
_FONT = "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def _html(heading, body, action, after, why):
    """The HTML version. Everything that isn't fixed text is escaped, and nothing loads from anywhere."""
    e = html.escape

    def paras(text):
        return "".join(f'<p class="b-ink2" style="margin:0 0 16px;font-size:16px;line-height:24px;color:#46423e">{e(t)}</p>' for t in text.split("\n\n") if t)
    button = ""
    if action:
        label, url = e(action[0]), e(action[1])
        button = (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0 24px"><tr>'
                  f'<td class="b-mark" bgcolor="#17693f" style="background:#17693f;border-radius:10px">'
                  f'<a class="b-on" href="{url}" style="display:inline-block;padding:14px 24px;font-size:16px;line-height:20px;font-weight:600;color:#ffffff;text-decoration:none">{label}</a></td></tr></table>'
                  f'<p class="b-muted" style="margin:0 0 16px;font-size:14px;line-height:20px;color:#5c5752">If the button doesn\'t work, open this link:<br>'
                  f'<a class="b-link" href="{url}" style="color:#17693f;word-break:break-all">{url}</a></p>')
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark"><title>{e(heading)}</title><style>{_CSS}</style></head>'
            f'<body class="b-bg" style="margin:0;padding:0;background:#d9d6d1">'
            f'<table role="presentation" class="b-bg" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#d9d6d1" style="background:#d9d6d1"><tr><td align="center" style="padding:32px 16px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:520px;text-align:left;{_FONT}">'
            f'<tr><td style="padding:0 4px 16px"><table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td class="b-mark b-on" aria-hidden="true" width="34" height="34" align="center" bgcolor="#17693f" style="width:34px;height:34px;background:#17693f;border-radius:10px;color:#ffffff;font-size:20px;line-height:34px;font-weight:600">$</td>'
            f'<td class="b-ink" style="padding-left:12px;font-size:18px;font-weight:600;color:#1d1b19">Budget</td></tr></table></td></tr>'
            f'<tr><td class="b-card" bgcolor="#f8f7f5" style="background:#f8f7f5;border-radius:16px;padding:28px 24px 12px">'
            f'<h1 class="b-ink" style="margin:0 0 16px;font-size:24px;line-height:30px;font-weight:600;color:#1d1b19">{e(heading)}</h1>{paras(body)}{button}{paras(after)}</td></tr>'
            f'<tr><td class="b-muted" style="padding:16px 4px 0;font-size:14px;line-height:20px;color:#5c5752">{e(why)}</td></tr>'
            f'</table></td></tr></table></body></html>')


def build(to, subject, body, action=None, after="", why=WHY_ALERT):
    """One email, as plain text and as HTML. action: (button text, link)."""
    name, address = parseaddr(_env("SMTP_FROM") or _env("SMTP_USER"))
    msg = EmailMessage()
    msg["From"] = formataddr((name or SENDER, address))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate()
    msg["Message-ID"] = make_msgid(domain=address.rpartition("@")[2] or "localhost")   # not this machine's name
    msg["Auto-Submitted"] = "auto-generated"   # so an out-of-office doesn't answer it
    msg.set_content("\n\n".join(t for t in (body, f"{action[0]}:\n{action[1]}" if action else "", after, "-- \nBudget\n" + why) if t))
    msg.add_alternative(_html(subject, body, action, after, why), subtype="html")
    return msg


def send_test(to):
    """Raises if the mail server refuses."""
    url = app_url()
    return send(to, "Your budget app can send email", "Email is set up and working.\n\nPassword reset links and security alerts will look like this one.",
                action=("Open Budget", url) if url else None, why=WHY_TEST, wait=True)


def try_settings(settings, to):
    """Send a test with settings that aren't saved yet. Raises if the mail server refuses."""
    global _saved
    old = _saved
    _saved = settings
    try:
        send_test(to)
    finally:
        _saved = old


def send(to, subject, body, wait=False, **parts):
    """Send an email (see build for the parts). In the background unless wait=True (then errors raise)."""
    if not enabled() or not to:
        return False
    msg = build(to, subject, body, **parts)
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
