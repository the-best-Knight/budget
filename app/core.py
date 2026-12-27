"""What every part of the API shares: the page build, who is asking, the input shapes and small helpers."""
import hashlib
import json
import os
import re
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal, Optional
from urllib.parse import urlparse

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field, ValidationError, field_validator

from . import audit, auth, db, importer, mail, oidc, subs
from .domain import budget, plan, plans
from .domain import rules as rules_mod
from .domain import accounts as accounts_domain
from .domain import spending as spending_domain
from .repos import spending as spending_repo
from .repos import accounts as accounts_repo
from .models.common import MONEY, MONTH_RE, Cents, IsoDate, Name, YearMonth, _iso, _ym  # noqa: F401
from .models.accounts import CARD_COLORS, AccountIn, PaymentIn  # noqa: F401
from .models.spending import (CategorizeIn, CategoryChange, CategoryIn, ColumnsIn, ImportIn, OnTripIn,  # noqa: F401
                              RuleIn, TransactionIn, TripIn, TripPayIn)
from .models.income import IncomeIn, IncomeLogIn, PayInIn, PaycheckIn, PayPartIn, PayPartsIn, PayUndoIn  # noqa: F401
from .models.planning import AssetIn, DebtIn, GoalIn, GoalMoveIn, PlanPrefsIn, RetirePrefsIn, RetirementIn  # noqa: F401
from .models.bills import BillIn, SubIn  # noqa: F401
from .models.budgeting import CURRENCIES, BudgetPrefsIn, MonthIn, SettingsIn  # noqa: F401
from .models.people import (ACCENTS, DEFAULT_PREFS, DENSITY, ICONS, MOTION, START, SURFACES, TEXT_SIZES,  # noqa: F401
                            THEMES, TOOLS, PrefsIn)


VERSION = "1.1.0"   # bump with each release; the git tag is v + this
STATIC = Path(__file__).parent / "static"


# The page's script is kept as one file per part of the app in static/js and sent as one script,
# joined in file-name order. They share one scope (the first file opens it, the last closes it),
# so nothing else changes and there's no build step.
APP_JS = "".join(f.read_text() for f in sorted((STATIC / "js").glob("*.js")))


def _build():
    """A short fingerprint of the page, script and styles. It changes with every release, so an
    old copy of the app still open on a phone can tell it's out of date."""
    h = hashlib.sha256()
    for part in ((STATIC / "index.html").read_bytes(), APP_JS.encode(), (STATIC / "app.css").read_bytes(),
                 (STATIC / "look.js").read_bytes()):
        h.update(part)
    return h.hexdigest()[:12]


BUILD = _build()
# The page names its script and styles with the build, so a browser never mixes old and new files.
INDEX_HTML = ((STATIC / "index.html").read_text()
              .replace('href="/static/app.css"', f'href="/static/app.css?v={BUILD}"')
              .replace('src="/static/app.js"', f'src="/static/app.js?v={BUILD}"')
              .replace('src="/static/look.js"', f'src="/static/look.js?v={BUILD}"')
              .replace("<head>", f'<head>\n<meta name="build" content="{BUILD}">', 1))
MAX_BODY = 6 * 1024 * 1024


def ctx(request: Request):
    conn = db.connect()
    try:
        user = auth.current_user(request, conn)
        if user is None:
            raise HTTPException(401, "Please log in.")
        request.state.user = user
        if (request.method not in ("GET", "HEAD") and not user["is_admin"] and not user["can_edit"]
                and request.url.path not in SELF_SERVICE and not request.url.path.startswith("/api/me/passkeys")):
            raise HTTPException(403, "You have view-only access. Ask an admin if you need to make changes.")
        yield conn, user["household_id"]
    finally:
        conn.close()


def loading_ctx(request: Request):
    """Like ctx, for the one write that is part of opening a month (its due subscription charges
    become purchases), which anyone signed in to the household may cause, view-only people too,
    as when GET /api/state did it. Use it for nothing else."""
    conn = db.connect()
    try:
        user = auth.current_user(request, conn)
        if user is None:
            raise HTTPException(401, "Please log in.")
        request.state.user = user
        yield conn, user["household_id"]
    finally:
        conn.close()


# What a view-only person may still change: their own look, name, icon and password.
SELF_SERVICE = {"/api/me/prefs", "/api/password", "/api/me/delete", "/api/me/email", "/api/me/email/confirm", "/api/me/email/resend", "/api/me/two-step/start",
                "/api/me/two-step/confirm", "/api/me/two-step/off", "/api/me/two-step/codes", "/api/me/confirm", "/api/me/oidc/start", "/api/me/oidc",
                "/api/me/pw-upgrade/later", "/api/me/notices/seen",
                "/api/me/alerts", "/api/me/alerts/status", "/api/me/alerts/off", "/api/me/alerts/test"}
ROLES = ("admin", "editor", "viewer")


def role_of(u):
    return "admin" if u["is_admin"] else ("editor" if u["can_edit"] else "viewer")


def admin_ctx(request: Request, c=Depends(ctx)):
    """A household admin or the server's admin."""
    if not request.state.user["is_admin"]:
        raise HTTPException(403, "Only an admin can do that.")
    return c


def server_ctx(request: Request, c=Depends(ctx)):
    """Only whoever runs the server: email, the app's address, backups, new households."""
    if not request.state.user["server_admin"]:
        raise HTTPException(403, "Only the server's admin can do that.")
    if request.method not in ("GET", "HEAD"):
        auth.require_recent(request)   # changing the server needs a password typed in the last 15 minutes
    return c


def _manageable(conn, me, user_id):
    """The user row an admin may change. A household admin reaches only people in their own household,
    and never a server admin; someone in another household looks the same as nobody at all."""
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None or (not me["server_admin"] and row["household_id"] != me["household_id"]):
        raise HTTPException(404, "No such user.")
    if not me["server_admin"] and row["server_admin"]:
        raise HTTPException(403, "Only the server's admin can change that account.")
    return row


# ---------- input shapes (amounts are cents): one file per context in app/models ----------


# table -> (model, {field: table it must belong to}, has position column)
RESOURCES = {
    "accounts": (AccountIn, {}, True),
    "categories": (CategoryIn, {}, True),
    "rules": (RuleIn, {"category_id": "categories"}, True),
    "bills": (BillIn, {"account_id": "accounts"}, True),
    "transactions": (TransactionIn, {"account_id": "accounts", "category_id": "categories"}, False),
    "subscriptions": (SubIn, {"account_id": "accounts", "category_id": "categories"}, True),
    "payments": (PaymentIn, {"account_id": "accounts", "from_id": "accounts"}, False),
    "incomes": (IncomeIn, {}, True),
    "income_log": (IncomeLogIn, {}, False),
    "goals": (GoalIn, {"account_id": "accounts"}, True),
    "debts": (DebtIn, {}, True),
    "assets": (AssetIn, {}, True),
    "retirement": (RetirementIn, {}, True),
    "pay_parts": (PayPartIn, {"income_id": "incomes"}, True),
    "trips": (TripIn, {}, True),
    "trip_pay": (TripPayIn, {"trip_id": "trips"}, False),
}
Kind = Literal["accounts", "categories", "rules", "bills", "transactions", "subscriptions", "payments",
               "incomes", "goals", "debts", "assets", "retirement", "income_log",
               "pay_parts", "trips", "trip_pay"]
# A purchase counts in its budget month: the month it was moved to, or else its date's month.
BM = "COALESCE(budget_month, substr(date, 1, 7))"


def _rows(conn, sql, *args):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _owned(conn, table, row_id, hh):
    if row_id is None:
        return
    if not conn.execute(f"SELECT 1 FROM {table} WHERE id = ? AND household_id = ?", (row_id, hh)).fetchone():
        raise HTTPException(404, "That item wasn't found. Reload the page and try again.")


def trip_open(conn, trip_id):
    """A settled trip's numbers are already in the budget, so it has to be opened again before they change
    (domain.spending.check_trip_open)."""
    spending_domain.check_trip_open(spending_repo.trip_settled(conn, trip_id))


def _validate(kind, body, conn, hh):
    model, refs, _ = RESOURCES[kind]
    try:
        data = model.model_validate(body).model_dump()
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False))
    for field, table in refs.items():
        if field == "from_id" and data.get(field) is None:   # optional: no source means checking
            continue
        _owned(conn, table, data.get(field), hh)
    if kind == "trip_pay":
        trip_open(conn, data["trip_id"])
    if kind == "goals" and data["account_id"] is not None:
        accounts_domain.check_bucket_account(accounts_repo.kind_of(conn, hh, data["account_id"]))
    if kind == "payments":
        src = data.get("from_id")
        accounts_domain.check_payment(accounts_repo.kind_of(conn, hh, data["account_id"]),
                                      accounts_repo.kind_of(conn, hh, src) if src else None,
                                      bool(src) and src == data["account_id"], data["amount"])
    return data


def _month(month):
    if not MONTH_RE.match(month or ""):
        raise HTTPException(422, "Something went wrong. Try refreshing the page.")
    return month


def _password_mode():
    if auth.MODE != "password":
        raise HTTPException(404, "Passwords are handled by Cloudflare Access here.")


def _user_out(conn, u):
    hh = conn.execute("SELECT name FROM households WHERE id = ?", (u["household_id"],)).fetchone()["name"]
    return {"username": u["username"], "is_admin": bool(u["is_admin"]), "role": role_of(u), "household": hh,
            "prefs": _prefs(u), "email": u["email"] or "", "email_ok": bool(u["email_ok"]), "two_step": bool(u["totp_on"]), "email_on": mail.enabled(),
            "server_admin": bool(u["server_admin"]), "pw_upgrade": u["pw_upgrade"] == 1,
            "pw_min": auth.min_password(conn, u), "notices": audit.unseen(conn, u["id"])}


def _prefs(u):
    try:
        saved = json.loads(u["prefs"] or "{}")
        return PrefsIn.model_validate({k: v for k, v in saved.items() if k in DEFAULT_PREFS}).model_dump()
    except (ValueError, ValidationError):
        return dict(DEFAULT_PREFS)  # anything unreadable falls back to the defaults


# The app's address, as typed by an admin: used for invite and reset links.
APP_URL_RE = re.compile(r"https?://[A-Za-z0-9.:\[\]-]{1,200}(/[A-Za-z0-9._~/-]*)?")

__all__ = [n for n in list(globals()) if not n.startswith('__')]   # the routes import all of it, helpers included
