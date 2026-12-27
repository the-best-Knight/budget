"""Deleting data: a month, all history, a whole household, your own login."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import auth
from .core import BM, _month, admin_ctx, ctx
from .repos import accounts as accounts_repo
from .services import spending as spending_service

router = APIRouter()


# ---------- deleting data: a month, all history, a whole household, your own login ----------
# Rows deleted here are overwritten in the file (secure_delete) and the file is compacted after the
# big ones. Daily backups are whole-server copies, so deleted data stays in them until they age out.
HISTORY = ("transactions", "imports", "payments", "income_log", "paychecks", "months", "bill_marks", "networth", "goal_log", "trip_pay", "trips")
# Everything a household owns, children before parents, so foreign keys never block a delete.
HOUSEHOLD_TABLES = ("push_devices", "bill_marks", "trip_pay", "pay_parts", "trips", "transactions", "imports", "payments", "subscriptions", "bills", "found_dismissed", "rules", "paychecks",
                    "income_log", "incomes", "months", "settings", "retirement", "goal_log", "goals", "debts", "assets",
                    "networth", "categories", "accounts")


class MonthPick(BaseModel):
    month: str
    confirm: str = Field(default="", max_length=20)   # the month typed again, so one tap can't wipe it


class Confirm(BaseModel):
    confirm: str = Field(default="", max_length=100)
    password: str = Field(default="", max_length=auth.MAX_PASSWORD)


def _household_name(conn, hh):
    return conn.execute("SELECT name FROM households WHERE id = ?", (hh,)).fetchone()[0]


def _check_typed(conn, hh, typed):
    if " ".join(typed.split()).lower() != _household_name(conn, hh).lower():
        raise HTTPException(422, "Type the household name exactly to confirm.")


def _check_password(conn, user, password):
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
    if not row or not row[0] or not auth.verify_password(password, row[0]):
        raise HTTPException(403, "That password isn\u2019t right.")


def _compact(conn):
    conn.commit()
    conn.execute("VACUUM")


@router.post("/api/data/remove-month")
def remove_month(body: MonthPick, c=Depends(ctx)):
    """One month's purchases, logged pay, hours, card payments, starting numbers and paid marks.
    Savings balances change back, the same as removing those one at a time: money that came out
    of savings goes back in, and money moved into savings comes back out. Buckets too."""
    conn, hh = c
    month = _month(body.month)
    if body.confirm.strip() != month:
        raise HTTPException(422, "Type the month (" + month + ") to confirm.")
    spending_service.check_month_removable(conn, hh, month)
    with conn:
        for r in conn.execute(f"SELECT account_id, amount FROM transactions WHERE household_id = ? AND {BM} = ?", (hh, month)).fetchall():
            accounts_repo.savings_effect(conn, hh, r[0], r[1], -1)
        for r in conn.execute("SELECT account_id, from_id, amount FROM payments WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month)).fetchall():
            accounts_repo.savings_effect(conn, hh, r["from_id"], r["amount"], -1)
            accounts_repo.savings_effect(conn, hh, r["account_id"], -r["amount"], -1)
        conn.execute("UPDATE goals SET saved = MAX(0, saved - (SELECT COALESCE(SUM(l.amount), 0) FROM goal_log l WHERE l.goal_id = goals.id "
                     "AND substr(l.date, 1, 7) = ?)) WHERE household_id = ?", (month, hh))
        conn.execute("DELETE FROM goal_log WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month))
        n = conn.execute(f"DELETE FROM transactions WHERE household_id = ? AND {BM} = ?", (hh, month)).rowcount
        conn.execute("DELETE FROM payments WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM income_log WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM trip_pay WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM paychecks WHERE household_id = ? AND substr(payday, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM months WHERE household_id = ? AND month = ?", (hh, month))
        conn.execute("DELETE FROM bill_marks WHERE household_id = ? AND month = ?", (hh, month))
    return {"ok": True, "purchases": n}


@router.post("/api/data/start-over")
def start_over(body: Confirm, request: Request, c=Depends(admin_ctx)):
    """Every purchase and all history, gone. Pay, cards, categories, bills and the rest of the setup stay.
    Admins only, with their password, the same as deleting the household."""
    conn, hh = c
    _check_typed(conn, hh, body.confirm)
    _check_password(conn, request.state.user, body.password)
    with conn:
        for t in HISTORY:
            conn.execute(f"DELETE FROM {t} WHERE household_id = ?", (hh,))
        conn.execute("DELETE FROM sub_charges WHERE sub_id IN (SELECT id FROM subscriptions WHERE household_id = ?)", (hh,))
    _compact(conn)
    return {"ok": True}


@router.post("/api/admin/delete-household")
def delete_household(body: Confirm, request: Request, c=Depends(admin_ctx)):
    """This household and everyone in it. The last admin on a server with other households can't,
    since nobody would be left to run it."""
    conn, hh = c
    me = request.state.user
    _check_typed(conn, hh, body.confirm)
    _check_password(conn, me, body.password)
    others = conn.execute("SELECT COUNT(DISTINCT household_id) FROM users WHERE household_id != ?", (hh,)).fetchone()[0]
    admins_left = conn.execute("SELECT COUNT(*) FROM users WHERE server_admin = 1 AND household_id != ?", (hh,)).fetchone()[0]
    if others and not admins_left:
        raise HTTPException(409, "This household has the server\u2019s only admin, and other households still use the server. Remove them first.")
    remove_household(conn, hh)
    _compact(conn)
    return {"ok": True}


def remove_household(conn, hh):
    """Delete a household, everything it owns and everyone in it, in one transaction."""
    users = [r[0] for r in conn.execute("SELECT id FROM users WHERE household_id = ?", (hh,))]
    with conn:
        conn.execute("DELETE FROM sub_charges WHERE sub_id IN (SELECT id FROM subscriptions WHERE household_id = ?)", (hh,))
        for t in HOUSEHOLD_TABLES:
            conn.execute(f"DELETE FROM {t} WHERE household_id = ?", (hh,))
        conn.execute("DELETE FROM invites WHERE household_id = ?", (hh,))
        for uid in users:   # their sessions, reset links and sign-in history go with them
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
            conn.execute("DELETE FROM password_resets WHERE user_id = ?", (uid,))
            conn.execute("DELETE FROM login_events WHERE user_id = ?", (uid,))
            conn.execute("DELETE FROM passkeys WHERE user_id = ?", (uid,))
            conn.execute("UPDATE invites SET created_by = NULL WHERE created_by = ?", (uid,))
            conn.execute("UPDATE invites SET used_by = NULL WHERE used_by = ?", (uid,))
        conn.execute("DELETE FROM users WHERE household_id = ?", (hh,))
        conn.execute("DELETE FROM households WHERE id = ?", (hh,))


@router.post("/api/me/delete")
def delete_me(body: Confirm, request: Request, c=Depends(ctx)):
    """Your own login. The household's budget stays for the others in it."""
    conn, hh = c
    me = request.state.user
    _check_password(conn, me, body.password)
    if conn.execute("SELECT COUNT(*) FROM users WHERE household_id = ? AND id != ?", (hh, me["id"])).fetchone()[0] == 0:
        raise HTTPException(409, "You\u2019re the only one in this household. Delete the household instead, under Settings, Your data.")
    if me["server_admin"] and conn.execute("SELECT COUNT(*) FROM users WHERE server_admin = 1 AND id != ?", (me["id"],)).fetchone()[0] == 0:
        raise HTTPException(409, "You run this server, so your login can\u2019t be deleted.")
    with conn:
        conn.execute("UPDATE invites SET created_by = NULL WHERE created_by = ?", (me["id"],))
        conn.execute("UPDATE invites SET used_by = NULL WHERE used_by = ?", (me["id"],))
        conn.execute("DELETE FROM users WHERE id = ?", (me["id"],))   # sessions, resets and sign-ins cascade
    return {"ok": True}
