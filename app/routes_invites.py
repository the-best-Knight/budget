"""Invite links and the app’s own address."""
import hashlib
import json
import os
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import auth, db, mail
from .core import APP_URL_RE, ROLES, _password_mode, _prefs, _rows, admin_ctx, server_ctx
from .models.people import DEFAULT_PREFS
from .repos import households as households_repo

router = APIRouter()


# ---------- invite links: join this household, or start your own ----------


class InviteIn(BaseModel):
    where: Literal["mine", "new"]
    role: Literal[ROLES] = "editor"
    days: Literal[1, 3, 7, 30] = 7   # how long the link works


@router.post("/api/admin/invites", status_code=201)
def make_invite(body: InviteIn, request: Request, c=Depends(admin_ctx)):
    """A one-time link, good for 1 to 30 days. Only a hash is kept, so the link is shown once."""
    _password_mode()
    conn, hh = c
    if body.where == "new" and not request.state.user["server_admin"]:
        raise HTTPException(403, "Only the server's admin can invite someone to start their own budget.")
    token = secrets.token_urlsafe(24)
    role = body.role if body.where == "mine" else "admin"   # someone starting their own budget runs it
    cur = conn.execute("INSERT INTO invites (token_hash, household_id, role, created_by, expires_at) VALUES (?,?,?,?,?)",
                       (hashlib.sha256(token.encode()).hexdigest(), hh if body.where == "mine" else None, role,
                        request.state.user["id"], int(time.time()) + body.days * 24 * 3600))
    conn.commit()
    return {"id": cur.lastrowid, "token": token, "expires_at": int(time.time()) + body.days * 24 * 3600}


# ---------- the app's address: used in invite and reset links ----------


class AppUrlIn(BaseModel):
    url: str = Field(max_length=200)


@router.get("/api/admin/app-url")
def get_app_url(c=Depends(admin_ctx)):   # any admin may read it, to fill in invite links
    return {"url": mail.app_url(), "from_env": bool(os.environ.get("APP_URL", "").strip())}


@router.put("/api/admin/app-url")
def set_app_url(body: AppUrlIn, c=Depends(server_ctx)):
    """Where people open the app: your domain for outside your home, or the server's address
    on your home network. Links in invites and reset emails point here."""
    conn, _ = c
    url = body.url.strip().rstrip("/")
    if url and not APP_URL_RE.fullmatch(url):
        raise HTTPException(422, "Type the address like https://budget.example.com or http://192.168.1.20:8000.")
    with conn:
        conn.execute("DELETE FROM server_settings WHERE key = 'APP_URL'")
        if url:
            conn.execute("INSERT INTO server_settings (key, value) VALUES ('APP_URL', ?)", (url,))
    mail.load(conn)
    return {"url": mail.app_url()}


@router.get("/api/admin/invites")
def list_invites(request: Request, c=Depends(admin_ctx)):
    """Unused links: all of them for the server's admin, a household admin's own household's otherwise."""
    conn, hh = c
    rows = _rows(conn, "SELECT i.id, i.role, i.expires_at, i.household_id, h.name AS household FROM invites i "
                       "LEFT JOIN households h ON h.id = i.household_id WHERE i.used_by IS NULL AND i.expires_at > ? "
                       "AND (? OR i.household_id = ?) ORDER BY i.id DESC", int(time.time()), int(bool(request.state.user["server_admin"])), hh)
    return {"invites": rows}


@router.delete("/api/admin/invites/{invite_id}")
def cancel_invite(invite_id: int, request: Request, c=Depends(admin_ctx)):
    conn, hh = c
    conn.execute("DELETE FROM invites WHERE id = ? AND used_by IS NULL AND (? OR household_id = ?)",
                 (invite_id, int(bool(request.state.user["server_admin"])), hh))
    conn.commit()
    return {"ok": True}


def _invite(conn, token, request):
    """The invite for a link, or a plain refusal. Wrong links count like wrong passwords."""
    ip = auth.client_ip(request)
    auth.check_device(conn, ip)
    row = conn.execute("SELECT i.*, h.name AS household FROM invites i LEFT JOIN households h ON h.id = i.household_id "
                       "WHERE i.token_hash = ?", (hashlib.sha256((token or "").encode()).hexdigest(),)).fetchone()
    if row is None or row["used_by"] is not None or row["expires_at"] < time.time():
        auth.failed(conn, "(invite)", None, ip, request.headers.get("user-agent", ""))
        raise HTTPException(404, "This invite link has expired or was already used. Ask for a new one.")
    return row


@router.get("/api/invite")
def see_invite(token: str, request: Request):
    _password_mode()
    conn = db.connect()
    try:
        row = _invite(conn, token, request)
        inviter = conn.execute("SELECT username, prefs FROM users WHERE id = ?", (row["created_by"],)).fetchone()
        who = (_prefs(inviter)["name"] or inviter["username"]) if inviter else "Someone"
        return {"from": who, "household": row["household"], "own": row["household_id"] is None, "role": row["role"]}
    finally:
        conn.close()


class JoinIn(BaseModel):
    token: str = Field(max_length=100)
    name: str = Field(default="", max_length=40)
    username: str = Field(max_length=254)
    password: str = Field(max_length=auth.MAX_PASSWORD)
    household: str = Field(default="", max_length=60)   # for their own budget


@router.post("/api/invite/accept")
def accept_invite(body: JoinIn, request: Request, response: Response):
    """Make an account from an invite link and sign in. They choose their own password."""
    _password_mode()
    conn = db.connect()
    try:
        row = _invite(conn, body.token, request)
        username = body.username.strip().lower()
        auth.check_username(username)
        auth.check_new_password(body.password, username=username)
        if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            raise HTTPException(409, "That username is taken. Try another.")
        # Claim the link before making anything, so two people sending it at once can't both get in.
        if conn.execute("UPDATE invites SET expires_at = 0 WHERE id = ? AND used_by IS NULL AND expires_at > ?",
                        (row["id"], int(time.time()))).rowcount != 1:
            conn.rollback()
            raise HTTPException(404, "This invite link has expired or was already used. Ask for a new one.")
        conn.commit()
        hh = row["household_id"]
        try:
            if hh is None:
                hh = households_repo.create_household(conn, households_repo.unused_household_name(conn, body.household or (body.name.strip() + "'s budget" if body.name.strip() else "My budget")))
            uid = households_repo.add_user_to(conn, username, hh, auth.hash_password(body.password), is_admin=row["role"] == "admin", can_edit=row["role"] != "viewer")
        except db.IntegrityError:   # the same username taken a moment ago: give the link back
            conn.rollback()
            conn.execute("UPDATE invites SET expires_at = ? WHERE id = ?", (row["expires_at"], row["id"]))
            conn.commit()
            raise HTTPException(409, "That username is taken. Try another.")
        # each person in a household gets a badge color nobody else there has (accent is green by default), so "D" and "C" look different
        used = {_prefs(u)["icon"] for u in conn.execute("SELECT prefs FROM users WHERE household_id = ? AND id != ?", (hh, uid))}
        icon = next((k for k in ("accent", "blue", "orange", "purple", "teal", "pink", "gray") if k not in used), "accent")
        conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps({**DEFAULT_PREFS, "name": " ".join(body.name.split()), "icon": icon, "welcomed": False}), uid))
        conn.execute("UPDATE invites SET used_by = ? WHERE id = ?", (uid, row["id"]))
        conn.commit()
        auth.record(conn, username, uid, auth.client_ip(request), request.headers.get("user-agent", ""), 1)
        auth.set_cookie(response, request, auth.create_session(conn, uid))
        return {"ok": True}
    finally:
        conn.close()
