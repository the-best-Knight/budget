"""Signing in, first-run setup, email and password resets, two-step sign-in, your preferences, and managing people."""
import hashlib
import json
import re
import secrets
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import audit, auth, db, demo, mail, oidc, routes_data
from .core import (
    APP_URL_RE,
    BUILD,
    ROLES,
    VERSION,
    _manageable,
    _password_mode,
    _prefs,
    _rows,
    _user_out,
    admin_ctx,
    ctx,
    role_of,
    server_ctx,
)
from .models.people import DEFAULT_PREFS, PrefsIn
from .repos import households as households_repo

router = APIRouter()


# ---------- login, first-run setup, users ----------
class SetupIn(BaseModel):
    code: str = Field(max_length=40)
    household: str = Field(min_length=1, max_length=60)
    name: str = Field(default="", max_length=40)   # what to call you in the app
    username: Optional[str] = Field(default=None, max_length=254)
    password: Optional[str] = Field(default=None, max_length=auth.MAX_PASSWORD)


class LoginIn(BaseModel):
    username: str = Field(max_length=254)
    password: str = Field(max_length=auth.MAX_PASSWORD)


class PasswordIn(BaseModel):
    current: str = Field(max_length=auth.MAX_PASSWORD)
    new: str = Field(max_length=auth.MAX_PASSWORD)


class NewUserIn(BaseModel):
    username: str = Field(max_length=254)
    household: str = Field(min_length=1, max_length=60)
    password: Optional[str] = Field(default=None, max_length=auth.MAX_PASSWORD)
    is_admin: bool = False
    role: Optional[Literal[ROLES]] = None   # wins over is_admin when given


class RoleIn(BaseModel):
    role: Literal[ROLES]


class ResetIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)




@router.get("/api/session")
def session(request: Request, response: Response):
    conn = db.connect()
    try:
        if demo.ON:
            return _demo_session(conn, request, response)
        out = {"mode": auth.MODE, "setup_needed": households_repo.user_count(conn) == 0, "user": None, "error": None, "build": BUILD, "version": VERSION,
               "email_reset": auth.MODE == "password" and mail.reset_ready(),
               "sso": oidc.NAME if auth.MODE == "password" and oidc.enabled() else None}
        if out["setup_needed"]:
            return out
        try:
            u = auth.current_user(request, conn)
        except HTTPException as e:
            out["error"] = e.detail
            return out
        if u:
            out["user"] = _user_out(conn, u)
        return out
    finally:
        conn.close()


def _demo_session(conn, request, response):
    out = {"mode": "demo", "demo": True, "demo_login": bool(demo.PASSWORD), "setup_needed": False, "user": None, "error": None, "build": BUILD, "version": VERSION, "email_reset": False}
    u = auth.current_user(request, conn)
    if u is None:
        if demo.PASSWORD:   # the page shows the sign-in form; the demo login makes the copy
            return out
        u = _demo_visitor(conn, request, response)
    out["user"] = _user_out(conn, u)
    return out


def _demo_visitor(conn, request, response):
    """A fresh sample budget for this visitor, signed in."""
    ip = auth.client_ip(request)
    demo.cleanup(conn, routes_data.remove_household)
    if demo.too_many(conn, ip):
        raise HTTPException(429, "Too many demo copies from here in the last hour. Try again later.")
    uid = demo.new_visitor(conn, db, DEFAULT_PREFS, ip)
    auth.set_cookie(response, request, auth.create_session(conn, uid))
    return conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def _demo_login(conn, body, request, response):
    """The shared demo login. Wrong tries count per device only, so a bot can't lock readers out."""
    if not demo.PASSWORD:
        raise HTTPException(403, "That's turned off in the demo.")
    ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
    auth.check_device(conn, ip)
    if not demo.login_ok(body.username, body.password):
        auth.failed(conn, "(demo)", None, ip, agent)
        raise HTTPException(401, "Wrong username or password.")
    _demo_visitor(conn, request, response)
    return {"ok": True}


@router.post("/api/setup")
def setup(body: SetupIn, request: Request, response: Response):
    conn = db.connect()
    try:
        if households_repo.user_count(conn) > 0:
            raise HTTPException(409, "Setup is already done.")
        ip = auth.client_ip(request)
        auth.check_device(conn, ip)
        if not auth.setup_code_ok(body.code):
            auth.failed(conn, "(setup)", None, ip, request.headers.get("user-agent", ""))
            raise HTTPException(403, "That setup code isn't right. Run the command again and copy the code it shows.")
        if auth.MODE == "cloudflare":
            username, pw_hash = auth.access_email(request), None
        else:
            username = (body.username or "").strip().lower()
            auth.check_username(username)
            auth.check_new_password(body.password, username=username)
            pw_hash = auth.hash_password(body.password)
        uid = households_repo.add_user(conn, username, body.household.strip(), pw_hash, is_admin=True, server_admin=True)
        if body.name.strip():
            conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps({**DEFAULT_PREFS, "name": " ".join(body.name.split()), "welcomed": False}), uid))
            conn.commit()
        auth.SETUP_CODE = None
        if auth.MODE == "password":
            auth.set_cookie(response, request, auth.create_session(conn, uid))
        return {"ok": True}
    finally:
        conn.close()


@router.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    if demo.ON:
        conn = db.connect()
        try:
            return _demo_login(conn, body, request, response)
        finally:
            conn.close()
    _password_mode()
    conn = db.connect()
    try:
        ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
        try:
            user = auth.login(conn, body.username, body.password, ip, agent)
        except HTTPException as e:
            if getattr(e, "just_locked", False):
                audit.record(conn, e.user["username"], "Locked after too many wrong passwords", ip)
                _alert(conn, e.user, "Your budget account was locked",
                       "Someone typed the wrong password for your account several times, so it's locked for a while.\n\n"
                       "If that was you, wait and try again. If it wasn't, change your password when you can sign in.")
            raise
        if user["totp_on"]:   # right password; now the code from the authenticator app
            return {"two_step": True, "ticket": auth.new_ticket(user["id"])}
        auth.record(conn, user["username"], user["id"], ip, agent, 1)
        auth.set_cookie(response, request, auth.create_session(conn, user["id"]))
        return {"ok": True}
    finally:
        conn.close()


class CodeIn(BaseModel):
    ticket: str = Field(max_length=100)
    code: str = Field(max_length=20)


@router.post("/api/login/code")
def login_code(body: CodeIn, request: Request, response: Response):
    """Second step: the 6-digit code, or a backup code. Wrong codes count toward the lockout."""
    _password_mode()
    conn = db.connect()
    try:
        uid = auth.ticket_user(body.ticket)
        if uid is None:
            raise HTTPException(401, "That took too long. Log in again.")
        user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
        auth.check_allowed(conn, user["username"], ip)
        ok = auth.totp_ok(user["totp_secret"], body.code, user["id"], conn=conn)
        if not ok:
            left = auth.use_backup_code(user["backup_codes"], body.code)
            if left is not None:
                conn.execute("UPDATE users SET backup_codes = ? WHERE id = ?", (json.dumps(left), user["id"]))
                conn.commit()
                ok = True
                if len(left) <= 2:
                    _alert(conn, user, "You're almost out of backup codes", f"You have {len(left)} backup codes left for two-step sign-in. "
                           "Make new ones in Settings, Account info.")
        if not ok:
            if auth.failed(conn, user["username"], user["id"], ip, agent):
                audit.record(conn, user["username"], "Locked after too many wrong two-step codes", ip)
                _alert(conn, user, "Your budget account was locked", "Someone had your password but typed wrong two-step codes several times, "
                       "so your account is locked for a while. If that wasn't you, change your password right away.")
            raise HTTPException(401, "That code didn't work. Check the app and try again.")
        auth.end_ticket(body.ticket)
        auth.record(conn, user["username"], user["id"], ip, agent, 1)
        auth.set_cookie(response, request, auth.create_session(conn, user["id"]))
        return {"ok": True}
    finally:
        conn.close()


class ConfirmIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)


@router.post("/api/me/confirm")
def confirm_password(body: ConfirmIn, request: Request, c=Depends(ctx)):
    """Type your password again before something sensitive. Good for 15 minutes on this device.
    Wrong tries count toward the same lock as sign-in."""
    _password_mode()
    conn, _ = c
    me = request.state.user
    ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
    auth.check_allowed(conn, me["username"], ip)
    if not auth.verify_password(body.password, me["password_hash"]):
        auth.failed(conn, me["username"], me["id"], ip, agent)
        raise HTTPException(403, "That password isn't right.")
    auth.mark_recent(conn, request)
    return {"ok": True}


@router.get("/api/me/recent")
def recent(request: Request, c=Depends(ctx)):
    """Whether a password was typed on this device in the last 15 minutes."""
    return {"recent": auth.is_recent(request)}


@router.post("/api/logout")
def logout(request: Request, response: Response):
    conn = db.connect()
    try:
        auth.end_session(conn, auth.session_token(request))
    finally:
        conn.close()
    auth.clear_cookie(response, request)
    return {"ok": True}


@router.post("/api/me/pw-upgrade/later")
def pw_upgrade_later(request: Request, c=Depends(ctx)):
    """Not now on the ask to pick a longer password. It's only asked once."""
    conn, _ = c
    conn.execute("UPDATE users SET pw_upgrade = 2 WHERE id = ? AND pw_upgrade = 1", (request.state.user["id"],))
    conn.commit()
    return {"ok": True}


@router.post("/api/password")
def change_password(body: PasswordIn, request: Request, response: Response, c=Depends(ctx)):
    _password_mode()
    conn, _ = c
    me = request.state.user
    if not auth.verify_password(body.current, me["password_hash"]):
        raise HTTPException(403, "Your current password is wrong.")
    auth.check_new_password(body.new, conn, me)
    conn.execute("UPDATE users SET password_hash = ?, pw_upgrade = 0 WHERE id = ?", (auth.hash_password(body.new), me["id"]))
    auth.end_other_sessions(conn, me["id"])   # every session, this one too, then a new token for this device
    auth.set_cookie(response, request, auth.create_session(conn, me["id"]))
    _alert(conn, me, "Your budget password was changed", "The password for your budget account was just changed. "
           "If that wasn't you, ask your admin to reset it right away.")
    return {"ok": True}


# ---------- email: your address, password reset links, security alerts ----------
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
RESET_SECONDS = 30 * 60
CONFIRM_SECONDS = 24 * 3600
CONFIRMS_AN_HOUR = 5   # so nobody can fill a stranger's inbox


def _alert(conn, user, subject, body):
    """A security alert: always in the app's notices, and by email too if they confirmed an address and email is set up."""
    if user is None:
        return
    audit.notify(conn, user["id"], subject, body)
    if user["email"] and user["email_ok"]:
        mail.send(user["email"], subject, body)


class EmailIn(BaseModel):
    email: str = Field(default="", max_length=254)
    password: str = Field(default="", max_length=auth.MAX_PASSWORD)


def _send_confirm(conn, me, email):
    """Email a link that proves the address is theirs. False when the server can't send links."""
    if not mail.reset_ready():
        return False
    now = int(time.time())
    conn.execute("DELETE FROM email_confirms WHERE sent_at < ?", (now - CONFIRM_SECONDS,))
    if conn.execute("SELECT COUNT(*) FROM email_confirms WHERE user_id = ? AND sent_at > ?", (me["id"], now - 3600)).fetchone()[0] >= CONFIRMS_AN_HOUR:
        raise HTTPException(429, "Too many confirmation emails. Wait an hour and try again.")
    token = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO email_confirms (token_hash, user_id, email, sent_at) VALUES (?,?,?,?)",
                 (hashlib.sha256(token.encode()).hexdigest(), me["id"], email, now))
    conn.commit()
    # No username in it: a mistyped address belongs to a stranger
    try:   # wait for it: the app may be holding this person at the email step, so a failure has to show
        mail.send(email, "Confirm your email", "Someone added this address to their budget account.\n\n"
                  "If that was you, open the link below within 24 hours and log in if it asks. After that, password reset links and security alerts can come here.",
                  action=("Confirm this email", mail.app_url() + "/?confirm=" + token),
                  after="If it wasn't you, ignore this email. Nothing else will be sent here.",
                  why="You got this because someone typed this address into a budget app.", wait=True)
    except Exception as e:
        conn.execute("DELETE FROM email_confirms WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))   # a failed one doesn't use up a try
        conn.commit()
        mail.log.warning("Confirmation email failed: %s", e.__class__.__name__)
        raise HTTPException(502, "The email couldn't be sent. Check the address, or try again later.")
    return True


@router.put("/api/me/email")
def set_my_email(body: EmailIn, request: Request, c=Depends(ctx)):
    """Asks for the password, so someone on a signed-in device can't point reset links at their own inbox.
    A new address does nothing until the link sent to it is opened."""
    conn, _ = c
    me = request.state.user
    email = body.email.strip()
    if email and not EMAIL_RE.match(email):
        raise HTTPException(422, "That doesn't look like an email address.")
    if auth.MODE == "password" and not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    old = me["email"] or ""
    if email == old and (me["email_ok"] or not email):
        return {"email": email, "email_ok": bool(me["email_ok"]), "sent": False}
    sent = bool(email) and _send_confirm(conn, me, email)
    with conn:
        conn.execute("UPDATE users SET email = ?, email_ok = 0 WHERE id = ?", (email or None, me["id"]))
        conn.execute("DELETE FROM password_resets WHERE user_id = ?", (me["id"],))   # links sent to the old address die
    if old and email != old:
        _alert(conn, me, "Your budget email was changed", "The email address on your budget account was just changed, "
               "so reset links and alerts no longer come here. If that wasn't you, ask your admin to reset your password right away.")
    return {"email": email, "email_ok": False, "sent": sent}


@router.post("/api/me/email/resend")
def resend_confirm(request: Request, c=Depends(ctx)):
    conn, _ = c
    me = request.state.user
    if not me["email"] or me["email_ok"]:
        raise HTTPException(409, "There's no address waiting to be confirmed.")
    if not _send_confirm(conn, me, me["email"]):
        raise HTTPException(503, "This server isn't set up to send email. Ask your admin.")
    return {"ok": True}


class ConfirmEmailIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


@router.post("/api/me/email/confirm")
def confirm_email(body: ConfirmEmailIn, request: Request, c=Depends(ctx)):
    """Needs both the link and being signed in to that account, so a stranger who gets the email
    after a typo can't make their inbox the place this account's reset links go."""
    conn, _ = c
    me = request.state.user
    row = conn.execute("SELECT * FROM email_confirms WHERE token_hash = ?", (hashlib.sha256(body.token.encode()).hexdigest(),)).fetchone()
    if row is None or row["user_id"] != me["id"] or row["email"] != me["email"] or row["sent_at"] < time.time() - CONFIRM_SECONDS:
        raise HTTPException(400, "That link has expired or is for another account or address. You can send a new one in Settings, under Account.")
    with conn:
        conn.execute("UPDATE users SET email_ok = 1 WHERE id = ? AND email = ?", (me["id"], row["email"]))
    return {"email": me["email"], "email_ok": True}


class ForgotIn(BaseModel):
    who: str = Field(min_length=1, max_length=254)


@router.post("/api/password/forgot")
def forgot_password(body: ForgotIn, request: Request):
    """Email a one-time reset link, only ever to the confirmed address on that username. The answer is the same whether or not the account exists
    or has a confirmed email, so this can't be used to find out who has an account."""
    _password_mode()
    done = {"message": "If that account exists and has a confirmed email, a reset link is on its way. It works for 30 minutes. No email? Ask your admin for a reset link."}
    if not mail.reset_ready():
        raise HTTPException(503, "This server isn't set up to send email. Ask your admin to reset your password.")
    conn = db.connect()
    try:
        ip, now = auth.client_ip(request), int(time.time())
        who = body.who.strip().lower()
        # at most 5 asks per device per 15 minutes, and one email per account per 5 minutes
        asks = conn.execute("SELECT COUNT(*) FROM login_events WHERE ip = ? AND result = 3 AND at > ?", (ip, now - 900)).fetchone()[0]
        if asks >= 5:
            raise HTTPException(429, "Too many reset requests from this device. Wait 15 minutes and try again.")
        auth.record(conn, who[:60], None, ip, "asked for a reset link", 3)
        user = conn.execute("SELECT * FROM users WHERE username = ?", (who,)).fetchone()
        if user is None or not user["email"] or not user["email_ok"] or not user["password_hash"]:
            return done
        recent = conn.execute("SELECT COUNT(*) FROM password_resets WHERE user_id = ? AND used = 0 AND expires_at BETWEEN ? AND ?",
                              (user["id"], now + RESET_SECONDS - 300, now + RESET_SECONDS)).fetchone()[0]   # an emailed one, not an admin's link
        if recent:
            return done
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO password_resets (token_hash, user_id, expires_at) VALUES (?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), user["id"], now + RESET_SECONDS))
        conn.commit()
        mail.send(user["email"], "Reset your budget password",
                  "Someone asked to reset the password for your budget account (" + user["username"] + ").\n\n"
                  "The link below works once, for 30 minutes.",
                  action=("Choose a new password", mail.app_url() + "/?reset=" + token),
                  after="If you didn't ask for this, ignore this email. Your password stays the same.",
                  why="You got this because someone asked for a password reset for your budget account.")
        return done
    finally:
        conn.close()


class ResetLinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    password: str = Field(max_length=auth.MAX_PASSWORD)


@router.post("/api/password/reset")
def reset_password(body: ResetLinkIn, request: Request):
    _password_mode()
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM password_resets WHERE token_hash = ?", (hashlib.sha256(body.token.encode()).hexdigest(),)).fetchone()
        if row is None or row["used"] or row["expires_at"] < time.time():
            raise HTTPException(400, "That reset link has expired or was already used. Ask your admin for a new one.")
        user = conn.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
        auth.check_new_password(body.password, conn, user)
        with conn:
            conn.execute("UPDATE users SET password_hash = ?, pw_upgrade = 0 WHERE id = ?", (auth.hash_password(body.password), user["id"]))
            conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ?", (user["id"],))   # every older link dies too
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        auth.record(conn, user["username"], user["id"], auth.client_ip(request), "password reset with a link", 2)   # clears a lock
        _alert(conn, user, "Your budget password was changed", "Your password was just reset with a reset link. "
               "If that wasn't you, ask your admin to reset it right away.")
        return {"ok": True}
    finally:
        conn.close()


@router.get("/api/admin/email")
def email_status(c=Depends(server_ctx)):
    """Where email stands. The saved password never comes back to the browser."""
    host = mail._env("SMTP_HOST")
    user, address = mail._env("SMTP_USER"), mail._env("SMTP_FROM") or mail._env("SMTP_USER")
    provider = next((k for k, v in mail.PROVIDERS.items() if v[0] == host), "other" if host else None)
    return {"enabled": mail.enabled(), "reset_ready": mail.reset_ready(), "app_url": mail.app_url(), "source": mail.source(),
            "provider": provider, "address": address, "username": user if user != address else "", "host": host,
            "port": int(mail._env("SMTP_PORT", "587") or 587), "security": mail._env("SMTP_SECURITY", "starttls"),
            "encrypted": db.encrypted()}


class EmailSetupIn(BaseModel):
    provider: Literal["gmail", "icloud", "yahoo", "other"]
    address: str = Field(max_length=254)
    password: str = Field(default="", max_length=200)   # blank keeps the saved one
    username: str = Field(default="", max_length=254)   # Other only: blank signs in with the address
    host: str = Field(default="", max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    app_url: str = Field(default="", max_length=200)


@router.put("/api/admin/email")
def email_setup(body: EmailSetupIn, request: Request, c=Depends(server_ctx)):
    """Save email settings, but only after a test email goes through with them."""
    conn, _ = c
    if mail.source() == "env":
        raise HTTPException(409, "Email is set in the server's .env file. Change it there.")
    address = body.address.strip()
    if not EMAIL_RE.match(address):
        raise HTTPException(422, "That doesn't look like an email address.")
    if body.provider == "other":
        host, port, sec = body.host.strip(), body.port, body.security
        if not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", host):
            raise HTTPException(422, "Type the mail server's address, like smtp.example.com.")
        problem = mail.security_problem(host, sec)
        if problem:
            raise HTTPException(422, problem)
    else:
        host, port, sec = mail.PROVIDERS[body.provider]
    password = body.password or mail._saved.get("SMTP_PASSWORD", "")
    if not password:
        raise HTTPException(422, "Type the app password for that email account.")
    app_url = body.app_url.strip().rstrip("/")
    if app_url and not APP_URL_RE.fullmatch(app_url):
        raise HTTPException(422, "The app address should look like https://budget.example.com.")
    user = (body.username.strip() if body.provider == "other" else "") or address   # some services sign in with a name, like Resend's "resend"
    settings = {"SMTP_HOST": host, "SMTP_PORT": str(port), "SMTP_SECURITY": sec, "SMTP_USER": user,
                "SMTP_PASSWORD": password, "SMTP_FROM": address, "APP_URL": app_url}
    me = request.state.user
    try:
        mail.try_settings(settings, me["email"] or address)
    except Exception:
        raise HTTPException(502, "The test email didn't go through. Check the address and app password and try again.")
    with conn:
        conn.execute("DELETE FROM server_settings WHERE key LIKE 'SMTP_%' OR key = 'APP_URL'")
        conn.executemany("INSERT INTO server_settings (key, value) VALUES (?, ?)", list(settings.items()))
    mail.load(conn)
    return {"ok": True, "sent_to": me["email"] or address}


@router.delete("/api/admin/email")
def email_off(c=Depends(server_ctx)):
    conn, _ = c
    if mail.source() == "env":
        raise HTTPException(409, "Email is set in the server's .env file. Change it there.")
    with conn:
        conn.execute("DELETE FROM server_settings WHERE key LIKE 'SMTP_%' OR key = 'APP_URL'")
    mail.load(conn)
    return {"ok": True}


@router.post("/api/admin/email/test")
def email_test(request: Request, c=Depends(server_ctx)):
    me = request.state.user
    if not mail.enabled():
        raise HTTPException(409, "Email isn't set up on this server yet.")
    if not me["email"]:
        raise HTTPException(409, "Add your email address in Account info first.")
    problem = mail.security_problem(mail._env("SMTP_HOST"), mail._env("SMTP_SECURITY", "starttls").lower())
    if problem:
        raise HTTPException(409, problem)   # say why, instead of a general failure
    try:
        mail.send_test(me["email"])
    except Exception:
        raise HTTPException(502, "The email server didn't accept it. Check the SMTP settings on the server.")
    return {"ok": True}


@router.put("/api/me/prefs")
def put_prefs(body: PrefsIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(body.model_dump()), request.state.user["id"]))
    conn.commit()
    return body.model_dump()


@router.get("/api/admin/users")
def admin_users(request: Request, c=Depends(admin_ctx)):
    """Everyone for the server's admin; a household admin sees only their own household."""
    conn, hh = c
    me = request.state.user
    users = _rows(conn, "SELECT u.id, u.username, u.is_admin, u.can_edit, u.server_admin, u.prefs, h.name AS household FROM users u "
                        "JOIN households h ON h.id = u.household_id WHERE ? OR u.household_id = ? ORDER BY h.name, u.username",
                  int(bool(me["server_admin"])), hh)
    now = int(time.time())
    for u in users:
        p = _prefs(u)
        u["role"], u["name"], u["icon"] = role_of(u), p["name"], p["icon"]
        u["two_step"] = bool(conn.execute("SELECT totp_on FROM users WHERE id = ?", (u["id"],)).fetchone()[0])
        until = auth.locked_until(conn, u["username"])
        u["locked_for"] = auth.how_long(until - now) if until > now else None
        u["server_admin"] = bool(u["server_admin"])
        del u["prefs"], u["can_edit"]
    households = [r[0] for r in conn.execute("SELECT name FROM households WHERE ? OR id = ? ORDER BY name",
                                             (int(bool(me["server_admin"])), hh))]
    return {"users": users, "households": households}


@router.post("/api/admin/users/{user_id}/unlock")
def admin_unlock(user_id: int, request: Request, c=Depends(admin_ctx)):
    """Clear a lock from too many wrong tries."""
    conn, _ = c
    row = _manageable(conn, request.state.user, user_id)
    auth.record(conn, row["username"], row["id"], auth.client_ip(request), "unlocked by an admin", 2)
    return {"ok": True}


# ---------- two-step sign-in: set up, backup codes, turn off ----------
class TwoStepCodeIn(BaseModel):
    code: str = Field(max_length=20)


class TwoStepPasswordIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)


@router.post("/api/me/two-step/start")
def two_step_start(body: TwoStepPasswordIn, request: Request, c=Depends(ctx)):
    """A new secret for the authenticator app (not on until a code confirms it).
    Asks for the password, so someone on a signed-in device can't turn on two-step with their own phone and lock you out."""
    _password_mode()
    conn, _ = c
    me = request.state.user
    if me["totp_on"]:
        raise HTTPException(409, "Two-step sign-in is already on.")
    if not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    secret = auth.totp_secret()
    conn.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, me["id"]))
    conn.commit()
    uri = auth.otpauth_uri(secret, me["username"])
    import segno
    qr = segno.make(uri, error="m")
    return {"secret": secret, "uri": uri, "qr": ["".join("1" if x else "0" for x in row) for row in qr.matrix]}


@router.post("/api/me/two-step/confirm")
def two_step_confirm(body: TwoStepCodeIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    me = request.state.user
    if me["totp_on"] or not me["totp_secret"]:
        raise HTTPException(409, "Start setting up two-step sign-in first.")
    if not auth.totp_ok(me["totp_secret"], body.code, me["id"], conn=conn):
        raise HTTPException(422, "That code didn't match. Check the time on your phone and try the newest code.")
    codes, hashes = auth.new_backup_codes()
    conn.execute("UPDATE users SET totp_on = 1, backup_codes = ? WHERE id = ?", (json.dumps(hashes), me["id"]))
    conn.commit()
    auth.end_other_sessions(conn, me["id"], auth.session_token(request))   # anyone else signed in has to pass it now
    _alert(conn, me, "Two-step sign-in is on", "Two-step sign-in was just turned on for your budget account. If that wasn't you, tell your admin.")
    return {"backup_codes": codes}


@router.post("/api/me/two-step/codes")
def two_step_codes(body: TwoStepPasswordIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    me = request.state.user
    if not me["totp_on"]:
        raise HTTPException(409, "Two-step sign-in is off.")
    if not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    codes, hashes = auth.new_backup_codes()
    conn.execute("UPDATE users SET backup_codes = ? WHERE id = ?", (json.dumps(hashes), me["id"]))
    conn.commit()
    return {"backup_codes": codes}


@router.post("/api/me/two-step/off")
def two_step_off(body: TwoStepPasswordIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    me = request.state.user
    if not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    auth.mark_recent(conn, request)
    conn.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, backup_codes = NULL WHERE id = ?", (me["id"],))
    conn.commit()
    auth.end_other_sessions(conn, me["id"], auth.session_token(request))
    _alert(conn, me, "Two-step sign-in is off", "Two-step sign-in was just turned off for your budget account. If that wasn't you, change your password.")
    return {"ok": True}


@router.post("/api/admin/users/{user_id}/two-step-off")
def admin_two_step_off(user_id: int, request: Request, c=Depends(admin_ctx)):
    """For someone who lost their phone and their backup codes."""
    auth.require_recent(request)
    conn, _ = c
    row = _manageable(conn, request.state.user, user_id)
    conn.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, backup_codes = NULL WHERE id = ?", (user_id,))
    conn.commit()
    auth.end_other_sessions(conn, user_id)   # signed out everywhere: they sign in again with just the password
    _alert(conn, row, "Two-step sign-in is off", "An admin turned off two-step sign-in for your budget account. You can turn it back on in Settings.")
    return {"ok": True}


# ---------- passkeys: sign in with Face ID, a fingerprint or the phone's PIN ----------
class PasskeyIn(BaseModel):
    id: str = Field(max_length=1400)
    client_data: str = Field(max_length=4000)
    auth_data: str = Field(max_length=4000)
    signature: str = Field(default="", max_length=2000)
    public_key: str = Field(default="", max_length=2000)
    alg: int = 0
    name: str = Field(default="", max_length=40)


@router.post("/api/passkey/start")
def passkey_start(request: Request):
    """A challenge for signing in. No username: the phone offers the passkeys it has for this site."""
    _password_mode()
    conn = db.connect()
    try:
        auth.check_device(conn, auth.client_ip(request))
    finally:
        conn.close()
    return {"challenge": auth.new_challenge(), "rp_id": auth.passkey_origin(request)[0]}


@router.post("/api/passkey/login")
def passkey_login(body: PasskeyIn, request: Request, response: Response):
    """A passkey stands in for the password and the two-step code: it can't be guessed, phished or reused.
    Wrong guesses at someone's password don't lock them out of this; failures here still count against the device."""
    _password_mode()
    conn = db.connect()
    try:
        ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
        auth.check_device(conn, ip)
        row = conn.execute("SELECT p.*, u.username FROM passkeys p JOIN users u ON u.id = p.user_id WHERE p.cred_id = ?", (body.id,)).fetchone()
        try:
            if not row:
                raise HTTPException(401, "This app doesn't know that passkey. It may have been removed. Log in with your password.")
            count = auth.passkey_ok(request, row, body.client_data, body.auth_data, body.signature)
        except HTTPException:
            auth.failed(conn, "(passkey)", None, ip, agent)
            raise
        conn.execute("UPDATE passkeys SET sign_count = ?, used_at = ? WHERE id = ?", (count, int(time.time()), row["id"]))
        auth.record(conn, row["username"], row["user_id"], ip, agent, 1)
        auth.set_cookie(response, request, auth.create_session(conn, row["user_id"]))
        return {"ok": True}
    finally:
        conn.close()


@router.get("/api/me/passkeys")
def my_passkeys(request: Request, c=Depends(ctx)):
    conn, _ = c
    return {"passkeys": _rows(conn, "SELECT id, name, created_at, used_at FROM passkeys WHERE user_id = ? ORDER BY id", request.state.user["id"])}


@router.post("/api/me/passkeys/start")
def passkey_add_start(body: TwoStepPasswordIn, request: Request, c=Depends(ctx)):
    """Asks for the password first, so someone who picked up an unlocked, signed-in phone can't add their own passkey."""
    _password_mode()
    conn, _ = c
    me = request.state.user
    if not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    have = [r[0] for r in conn.execute("SELECT cred_id FROM passkeys WHERE user_id = ?", (me["id"],))]
    return {"challenge": auth.new_challenge(me["id"]), "rp_id": auth.passkey_origin(request)[0], "user_id": str(me["id"]),
            "username": me["username"], "name": _prefs(me)["name"] or me["username"], "exclude": have, "algs": list(auth.PASSKEY_ALGS)}


@router.post("/api/me/passkeys", status_code=201)
def passkey_add(body: PasskeyIn, request: Request, c=Depends(ctx)):
    _password_mode()
    conn, _ = c
    me = request.state.user
    cred, der, count = auth.passkey_new(request, me["id"], body.id, body.client_data, body.auth_data, body.public_key, body.alg)
    if conn.execute("SELECT 1 FROM passkeys WHERE cred_id = ?", (cred,)).fetchone():
        raise HTTPException(409, "That passkey is already added.")
    name = " ".join(body.name.split()) or "Passkey"
    conn.execute("INSERT INTO passkeys (user_id, cred_id, public_key, alg, sign_count, name, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (me["id"], cred, der, body.alg, count, name, int(time.time())))
    conn.commit()
    _alert(conn, me, "A passkey was added", f"A passkey ({name}) was just added to your budget account. If that wasn't you, remove it in Settings, "
           "Account info, and change your password.")
    return my_passkeys(request, c)


@router.delete("/api/me/passkeys/{pk_id}")
def passkey_remove(pk_id: int, request: Request, c=Depends(ctx)):
    conn, _ = c
    conn.execute("DELETE FROM passkeys WHERE id = ? AND user_id = ?", (pk_id, request.state.user["id"]))
    conn.commit()
    return my_passkeys(request, c)


@router.get("/api/me/signins")
def my_signins(request: Request, c=Depends(ctx)):
    """Your last 10 sign-in tries, good and bad, so you'd notice someone guessing."""
    conn, _ = c
    me = request.state.user
    rows = _rows(conn, "SELECT result, ip, agent, at FROM login_events WHERE username = ? ORDER BY id DESC LIMIT 10", me["username"])
    return {"signins": rows}


@router.post("/api/admin/users", status_code=201)
def admin_add_user(body: NewUserIn, request: Request, c=Depends(admin_ctx)):
    conn, hh = c
    me = request.state.user
    if not me["server_admin"]:   # a household admin adds people to their own household only
        mine = conn.execute("SELECT name FROM households WHERE id = ?", (hh,)).fetchone()[0]
        if body.household.strip().lower() != mine.lower():
            raise HTTPException(403, "You can add people to your own household. The server's admin can make new ones.")
    username = body.username.strip().lower()
    auth.check_username(username)
    pw_hash = None
    if auth.MODE == "password":
        auth.check_new_password(body.password, username=username)
        pw_hash = auth.hash_password(body.password)
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise HTTPException(409, "That username is taken.")
    role = body.role or ("admin" if body.is_admin else "editor")
    return {"id": households_repo.add_user(conn, username, body.household.strip(), pw_hash, role == "admin", role != "viewer")}


@router.put("/api/admin/users/{user_id}/role")
def admin_set_role(user_id: int, body: RoleIn, request: Request, c=Depends(admin_ctx)):
    conn, _ = c
    if user_id == request.state.user["id"]:
        raise HTTPException(409, "You can't change your own access. Another admin can.")
    _manageable(conn, request.state.user, user_id)
    conn.execute("UPDATE users SET is_admin = ?, can_edit = ? WHERE id = ?",
                 (int(body.role == "admin"), int(body.role != "viewer"), user_id))
    conn.commit()
    auth.end_other_sessions(conn, user_id)   # new access, new session: they sign in again
    return {"ok": True}


@router.put("/api/admin/users/{user_id}/password")
def admin_reset_password(user_id: int, body: ResetIn, request: Request, c=Depends(admin_ctx)):
    _password_mode()
    conn, _ = c
    row = _manageable(conn, request.state.user, user_id)
    auth.check_new_password(body.password, conn, row)
    conn.execute("UPDATE users SET password_hash = ?, pw_upgrade = 0 WHERE id = ?", (auth.hash_password(body.password), user_id))
    auth.end_other_sessions(conn, user_id)  # sign them out everywhere
    return {"ok": True}


ADMIN_LINK_SECONDS = 24 * 3600


@router.post("/api/admin/users/{user_id}/reset-link")
def admin_reset_link(user_id: int, request: Request, c=Depends(admin_ctx)):
    """A one-time link the admin sends however they like (a text, in person), so a forgotten password
    needs no email. It works once, for 24 hours, and a new one cancels the old. The page builds the
    full link from its own address; only the token comes back, and only its hash is kept."""
    _password_mode()
    conn, _ = c
    row = _manageable(conn, request.state.user, user_id)
    if row["id"] == request.state.user["id"]:
        raise HTTPException(400, "Change your own password in Settings, Account info.")
    token, now = secrets.token_urlsafe(32), int(time.time())
    with conn:
        conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ?", (user_id,))
        conn.execute("INSERT INTO password_resets (token_hash, user_id, expires_at) VALUES (?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), user_id, now + ADMIN_LINK_SECONDS))
    audit.record(conn, request.state.user["username"], f"Made a password reset link for {row['username']}", auth.client_ip(request))
    return {"token": token, "hours": ADMIN_LINK_SECONDS // 3600}


class SeenIn(BaseModel):
    ids: list[int] = Field(max_length=100)


@router.post("/api/me/notices/seen")
def notices_seen(body: SeenIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    with conn:
        conn.executemany("UPDATE notices SET seen = 1 WHERE id = ? AND user_id = ?", [(i, request.state.user["id"]) for i in body.ids])
    return {"ok": True}


@router.delete("/api/admin/users/{user_id}")
def admin_remove_user(user_id: int, request: Request, c=Depends(admin_ctx)):
    conn, _ = c
    if user_id == request.state.user["id"]:
        raise HTTPException(409, "You can't remove yourself.")
    _manageable(conn, request.state.user, user_id)
    conn.execute("UPDATE invites SET created_by = NULL WHERE created_by = ?", (user_id,))
    conn.execute("UPDATE invites SET used_by = NULL WHERE used_by = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    return {"ok": True}
