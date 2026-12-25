"""Signing in through your own identity provider (OpenID Connect), and linking it in Settings.
What gets checked, and why, is in oidc.py."""
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from . import auth, db, oidc
from .core import ctx
from .routes_auth import TwoStepPasswordIn, _alert

router = APIRouter()


def _sso_on():
    if auth.MODE != "password" or not oidc.enabled():
        raise HTTPException(404, "Single sign-on isn't set up on this server.")


def _home(where=""):
    """Back to the page. Only a fixed word goes after the #, never anything the provider sent."""
    r = RedirectResponse("/" + where, status_code=303)
    r.delete_cookie(oidc.COOKIE, path="/api/oidc", httponly=True, samesite="lax", secure=oidc.secure_cookie())
    return r


def _keep_browser(response, browser):
    response.set_cookie(oidc.COOKIE, browser, max_age=oidc.STATE_SECONDS, path="/api/oidc", httponly=True,
                        samesite="lax", secure=oidc.secure_cookie())


@router.get("/api/oidc/start")
def sso_start(request: Request):
    """The "Sign in with ..." button: off to the provider."""
    _sso_on()
    conn = db.connect()
    try:
        auth.check_device(conn, auth.client_ip(request))
    except HTTPException:
        return _home("#signin-error=locked")
    finally:
        conn.close()
    try:
        url, browser = oidc.begin()
    except oidc.OidcError as e:
        return _home(f"#signin-error={e}")
    r = RedirectResponse(url, status_code=303)
    _keep_browser(r, browser)
    return r


@router.get("/api/oidc/callback")
def sso_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    """Back from the provider: sign in, or finish linking. Failures count against the device, like wrong passwords."""
    _sso_on()
    ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
    conn = db.connect()
    try:
        try:
            auth.check_device(conn, ip)
        except HTTPException:
            return _home("#signin-error=locked")
        try:
            issuer, subject, label, link_user = oidc.finish(state[:200], "" if error else code[:4000], request.cookies.get(oidc.COOKIE))
        except oidc.OidcError as e:
            if str(e) != "denied":
                auth.failed(conn, "(single sign-on)", None, ip, agent)
            return _home(f"#signin-error={e}")
        now = int(time.time())
        if link_user is not None:   # linking: the same person must still be signed in here
            me = auth.current_user(request, conn)
            if me is None or me["id"] != link_user:
                return _home("#signin-error=expired")
            other = conn.execute("SELECT user_id FROM oidc_links WHERE issuer = ? AND subject = ?", (issuer, subject)).fetchone()
            if other and other[0] != me["id"]:
                return _home("#signin-error=taken")
            conn.execute("DELETE FROM oidc_links WHERE user_id = ? AND issuer = ?", (me["id"], issuer))
            conn.execute("INSERT INTO oidc_links (user_id, issuer, subject, label, created_at) VALUES (?, ?, ?, ?, ?)",
                         (me["id"], issuer, subject, label, now))
            conn.commit()
            _alert(conn, me, f"{oidc.NAME} was linked", f"Your budget account can now be signed in to with {oidc.NAME}"
                   + (f" ({label})" if label else "") + ". If that wasn't you, unlink it in Settings, Account, and change your password.")
            return _home("#signin-linked")
        user = conn.execute("SELECT u.* FROM oidc_links l JOIN users u ON u.id = l.user_id WHERE l.issuer = ? AND l.subject = ?",
                            (issuer, subject)).fetchone()
        if user is None:
            return _home("#signin-error=unlinked")
        conn.execute("UPDATE oidc_links SET used_at = ? WHERE issuer = ? AND subject = ?", (now, issuer, subject))
        conn.commit()
        if user["totp_on"]:   # the provider stands in for the password; two-step sign-in still asks for its code
            return _home("#two-step=" + auth.new_ticket(user["id"]))
        auth.record(conn, user["username"], user["id"], ip, agent, 1)
        r = _home()
        auth.set_cookie(r, request, auth.create_session(conn, user["id"]))
        return r
    finally:
        conn.close()


@router.get("/api/me/oidc")
def my_sso(request: Request, c=Depends(ctx)):
    _sso_on()
    conn, _ = c
    row = None
    try:
        issuer = oidc.discovery()["issuer"]
        row = conn.execute("SELECT label, created_at, used_at FROM oidc_links WHERE user_id = ? AND issuer = ?",
                           (request.state.user["id"], issuer)).fetchone()
    except oidc.OidcError:
        row = conn.execute("SELECT label, created_at, used_at FROM oidc_links WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                           (request.state.user["id"],)).fetchone()
    return {"name": oidc.NAME, "linked": dict(row) if row else None}


@router.post("/api/me/oidc/start")
def my_sso_start(body: TwoStepPasswordIn, request: Request, response: Response, c=Depends(ctx)):
    """Asks for the password first, so someone at an unlocked, signed-in device can't link their own account to yours."""
    _sso_on()
    conn, _ = c
    me = request.state.user
    if not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    try:
        url, browser = oidc.begin(link_user=me["id"])
    except oidc.OidcError:
        raise HTTPException(502, f"The app couldn't reach {oidc.NAME}. Try again in a minute, or ask whoever runs the server.")
    _keep_browser(response, browser)
    return {"url": url}


@router.delete("/api/me/oidc")
def my_sso_unlink(request: Request, c=Depends(ctx)):
    _sso_on()
    conn, _ = c
    conn.execute("DELETE FROM oidc_links WHERE user_id = ?", (request.state.user["id"],))
    conn.commit()
    return {"name": oidc.NAME, "linked": None}
