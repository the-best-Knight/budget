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

from . import audit, auth, budget, db, importer, mail, oidc, plan, plans, subs
from . import rules as rules_mod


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
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_BODY = 6 * 1024 * 1024
MONEY = 1_000_000_000  # $10M in cents, a sanity cap on every amount
CARD_COLORS = ("blue", "green", "teal", "purple", "orange", "pink", "gold", "gray", "indigo", "olive", "brown", "sky", "mint", "rose", "plum")   # named card colors, light and dark in app.css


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


# What a view-only person may still change: their own look, name, icon and password.
SELF_SERVICE = {"/api/me/prefs", "/api/password", "/api/me/delete", "/api/me/email", "/api/me/email/confirm", "/api/me/email/resend", "/api/me/two-step/start",
                "/api/me/two-step/confirm", "/api/me/two-step/off", "/api/me/two-step/codes", "/api/me/confirm", "/api/me/oidc/start", "/api/me/oidc",
                "/api/me/pw-upgrade/later", "/api/me/notices/seen"}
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


# ---------- models (amounts are cents) ----------
Name = Annotated[str, Field(min_length=1, max_length=60)]
Cents = Annotated[int, Field(ge=0, le=MONEY)]


def _iso(v):
    date.fromisoformat(v)
    return v


def _ym(v):
    if not MONTH_RE.match(v):
        raise ValueError("must look like 2026-12")
    return v


IsoDate = Annotated[str, AfterValidator(_iso)]   # a real date, kept as text
YearMonth = Annotated[str, AfterValidator(_ym)]


class AccountIn(BaseModel):
    name: Name
    kind: Literal["credit", "checking", "cash", "emergency", "hysa"]
    csv_negative_is_spend: bool = True
    color: Optional[Literal[CARD_COLORS]] = None   # None follows the theme
    balance: int = Field(default=0, ge=-MONEY, le=MONEY)   # savings accounts only; below zero when overdrawn
    goal: Cents = 0
    credit_limit: Cents = 0                         # credit cards only
    kind_label: Optional[str] = Field(default=None, max_length=40)   # savings: a type of your own, like "Vacation fund"

    @field_validator("kind_label")
    @classmethod
    def _label(cls, v, info):
        return ((v or "").strip() or None) if info.data.get("kind") in ("emergency", "hysa") else None


class CategoryIn(BaseModel):
    name: Name
    monthly_limit: Cents
    counts: bool = True
    rollover: bool = False


class RuleIn(BaseModel):
    pattern: str = Field(min_length=1, max_length=60)
    category_id: int

    @field_validator("pattern")
    @classmethod
    def lower(cls, v):
        v = v.strip().lower()
        if not v:
            raise ValueError("pattern is empty")
        return v


class IncomeIn(BaseModel):
    name: Name
    amount: Cents
    schedule: Literal["monthly", "semimonthly", "biweekly", "weekly", "irregular"]
    day1: int = Field(default=1, ge=1, le=31)
    day2: Optional[int] = Field(default=None, ge=1, le=31)
    anchor: Optional[IsoDate] = None
    varies: bool = False   # the amount changes check to check, so forecasts treat it as an estimate
    hourly_rate: Cents = 0                                  # paid by the hour: cents an hour
    shift_hours: int = Field(default=0, ge=0, le=2400)      # usual hours a shift, hundredths
    keep_pct: int = Field(default=0, ge=0, le=10000)        # share kept after taxes; 0 = not known


class PayInIn(BaseModel):
    income_id: int
    payday: IsoDate
    amount: int = Field(gt=0, le=MONEY)      # take-home that landed
    make_usual: bool = False                  # fixed pay: this is the new usual paycheck


class PayUndoIn(BaseModel):
    log_id: int
    income_id: int
    prev_amount: int = Field(ge=0, le=MONEY)
    prev_keep: int = Field(ge=0, le=10000)


class PaycheckIn(BaseModel):
    income_id: int
    payday: IsoDate
    shifts: list[Annotated[int, Field(ge=0, le=20000)]] = Field(max_length=31)   # hours each day, or one total for the period; hundredths


class IncomeLogIn(BaseModel):
    date: IsoDate
    amount: int = Field(gt=0, le=MONEY)
    source: str = Field(default="", max_length=60)


class GoalIn(BaseModel):
    name: Name
    target: Cents
    saved: Cents = 0
    due: Optional[YearMonth] = None
    account_id: Optional[int] = None   # where it's kept: checking or a savings account


class GoalMoveIn(BaseModel):
    amount: int = Field(ge=-MONEY, le=MONEY)   # into the bucket, or below zero to take it out


class PayPartIn(BaseModel):
    income_id: int
    name: Name
    amount: Cents = 0   # a month, before taxes


class PayPartsIn(BaseModel):
    parts: list[tuple[Name, Cents]] = Field(max_length=20)


class TripIn(BaseModel):
    kind: Literal["tdy", "pcs", "other"] = "tdy"
    name: Name
    start: Optional[IsoDate] = None
    end: Optional[IsoDate] = None
    expected: Cents = 0

    @field_validator("end")
    @classmethod
    def after_start(cls, v, info):
        if v and info.data.get("start") and v < info.data["start"]:
            raise ValueError("The trip ends before it starts.")
        return v


class TripPayIn(BaseModel):
    trip_id: int
    date: IsoDate
    amount: int = Field(gt=0, le=MONEY)
    note: str = Field(default="", max_length=60)


class OnTripIn(BaseModel):
    trip_id: Optional[int] = None   # None takes the purchase off its trip


class DebtIn(BaseModel):
    name: Name
    balance: Cents
    apr: int = Field(default=0, ge=0, le=10000)
    minimum: Cents = 0


class AssetIn(BaseModel):
    name: Name
    value: Cents


class RetirementIn(BaseModel):
    name: Name
    balance: Cents = 0
    base_pay: Cents = 0
    pct: int = Field(default=0, ge=0, le=10000)
    monthly: Cents = 0
    match: Literal["none", "brs", "custom"] = "none"
    match_pct: int = Field(default=0, ge=0, le=10000)


class RetirePrefsIn(BaseModel):
    ret_age: Optional[int] = Field(default=None, ge=14, le=100)
    ret_at: int = Field(default=60, ge=20, le=100)
    ret_return: int = Field(default=600, ge=0, le=2000)


class PlanPrefsIn(BaseModel):
    checking_now: Optional[int] = Field(default=None, ge=-MONEY, le=MONEY)
    debt_extra: Cents = 0


class PaymentIn(BaseModel):
    account_id: int
    date: IsoDate
    amount: int = Field(ge=-MONEY, le=MONEY)   # negative sets up a starting balance
    note: str = Field(default="", max_length=60)
    from_id: Optional[int] = None   # a savings account it came out of; None is checking


class SubIn(BaseModel):
    name: Name
    amount: int = Field(ge=-MONEY, le=MONEY)
    every: Literal["week", "month", "quarter", "year"] = "month"
    start_date: IsoDate
    account_id: int
    category_id: Optional[int] = None
    active: bool = True


class BillIn(BaseModel):
    name: Name
    amount: Cents
    due_day: int = Field(ge=1, le=31)
    account_id: int


class TransactionIn(BaseModel):
    date: IsoDate
    description: str = Field(min_length=1, max_length=120)
    amount: int = Field(ge=-MONEY, le=MONEY)
    account_id: int
    category_id: Optional[int] = None
    budget_month: Optional[YearMonth] = None   # count it in this month instead of its date's month


class SettingsIn(BaseModel):
    plan: Cents


CURRENCIES = ("USD", "CAD", "EUR", "GBP", "AUD", "NZD", "MXN", "JPY", "CHF", "SEK")


class BudgetPrefsIn(BaseModel):
    currency: Literal[CURRENCIES]
    warn_at: int = Field(ge=50, le=100)


class MonthIn(BaseModel):
    paycheck1: Optional[int] = Field(default=None, ge=0, le=MONEY)
    paycheck2: Optional[int] = Field(default=None, ge=0, le=MONEY)
    checking_start: Optional[int] = Field(default=None, ge=-MONEY, le=MONEY)


class ColumnsIn(BaseModel):
    """Which header column holds each thing. Names as they appear in the file's header row."""
    date: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=120)
    amount: Optional[str] = Field(default=None, max_length=120)
    debit: Optional[str] = Field(default=None, max_length=120)
    credit: Optional[str] = Field(default=None, max_length=120)


class ImportIn(BaseModel):
    account_id: int
    csv: str = Field(default="", max_length=5 * 1024 * 1024)
    sample: bool = False                         # the demo's made-up bank file, built from the visitor's own copy
    columns: Optional[ColumnsIn] = None          # None uses the account's saved columns, or a guess
    negative_is_spend: Optional[bool] = None     # None uses the account's setting
    file_name: Optional[str] = Field(default=None, max_length=120)   # shown in the list of recent imports
    add: Optional[list[int]] = Field(default=None, max_length=20000)   # which rows to add; None adds the missing ones
    fix: list[int] = Field(default=[], max_length=20000)    # close amounts to change to the bank's ("Use bank amount")
    keep: list[int] = Field(default=[], max_length=20000)   # close amounts that are the same purchase ("Keep mine")


class CategoryChange(BaseModel):
    id: int
    category_id: Optional[int] = None


class CategorizeIn(BaseModel):
    changes: list[CategoryChange] = Field(min_length=1, max_length=500)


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
    """A settled trip's numbers are already in the budget, so it has to be opened again before they change."""
    if trip_id and conn.execute("SELECT settled FROM trips WHERE id = ?", (trip_id,)).fetchone()[0]:
        raise HTTPException(409, "That trip is settled. Open it again first.")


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
        if conn.execute("SELECT kind FROM accounts WHERE id = ?", (data["account_id"],)).fetchone()[0] not in ("checking", *db.SAVINGS_KINDS):
            raise HTTPException(422, "Keep a bucket in checking or a savings account.")
    if kind == "payments":
        to = conn.execute("SELECT kind FROM accounts WHERE id = ?", (data["account_id"],)).fetchone()[0]
        src = data.get("from_id") and conn.execute("SELECT kind FROM accounts WHERE id = ?", (data["from_id"],)).fetchone()[0]
        if src == "credit" or (data.get("from_id") and data["from_id"] == data["account_id"]):
            raise HTTPException(422, "A card can only be paid from checking, cash or savings.")
        if to != "credit" and (data["amount"] <= 0 or (to == "checking") == (src in (None, "checking"))):
            # a move between checking and savings: one side is checking, the other isn't
            raise HTTPException(422, "Move money between checking and a savings account.")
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


# Only fixed choices, each checked for contrast in light and dark (tests/test_look.py), so nobody
# can pick a combination that makes the page unreadable and lock themselves out of fixing it.
THEMES = ("system", "light", "dark")
ACCENTS = ("blue", "green", "teal", "purple", "orange", "pink")
TEXT_SIZES = ("normal", "large")
ICONS = ("accent",) + ACCENTS + ("gray",)   # profile icon color; "accent" follows the accent color
SURFACES = ("graphite", "classic", "stone", "slate", "sandstone", "granite", "marble", "basalt")
DENSITY = ("comfortable", "compact")
MOTION = ("system", "reduce")
START = ("overview", "purchases", "bills", "subscriptions", "reports")
DEFAULT_PREFS = {"theme": "system", "accent": "green", "surface": "graphite", "text": "normal", "name": "", "icon": "accent",
                 "density": "comfortable", "motion": "system", "start": "overview", "cents": True,
                 "privacy": False, "card": 0, "tools": None, "welcomed": True}
TOOLS = ("goals", "debt", "net", "retire", "trips")


class PrefsIn(BaseModel):
    theme: Literal[THEMES] = "system"
    accent: Literal[ACCENTS] = "green"
    text: Literal[TEXT_SIZES] = "normal"
    name: str = Field(default="", max_length=40)   # display name; blank means use the username
    icon: Literal[ICONS] = "accent"
    surface: Literal[SURFACES] = "graphite"   # the stone background
    density: Literal[DENSITY] = "comfortable"
    motion: Literal[MOTION] = "system"
    start: Literal[START] = "overview"     # which tab opens first
    cents: bool = True                     # False rounds amounts to whole dollars on screen
    privacy: bool = False                  # blur amounts until tapped
    card: int = Field(default=0, ge=0)     # default "Paid with" account; 0 = the last one used
    # Extra tools shown under Plan. None = show the ones that already have something in them.
    tools: Optional[list[Literal[TOOLS]]] = Field(default=None, max_length=len(TOOLS))
    welcomed: bool = True                  # False until a new person has seen the welcome receipt

    @field_validator("name")
    @classmethod
    def tidy(cls, v):
        return " ".join(v.split())


def _prefs(u):
    try:
        saved = json.loads(u["prefs"] or "{}")
        return PrefsIn.model_validate({k: v for k, v in saved.items() if k in DEFAULT_PREFS}).model_dump()
    except (ValueError, ValidationError):
        return dict(DEFAULT_PREFS)  # anything unreadable falls back to the defaults


# The app's address, as typed by an admin: used for invite and reset links.
APP_URL_RE = re.compile(r"https?://[A-Za-z0-9.:\[\]-]{1,200}(/[A-Za-z0-9._~/-]*)?")

__all__ = [n for n in list(globals()) if not n.startswith('__')]   # the routes import all of it, helpers included
