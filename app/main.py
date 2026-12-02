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
from pydantic import BaseModel, Field, ValidationError, field_validator

from . import auth, budget, db, importer, mail, plan, plans, subs
from . import rules as rules_mod

STATIC = Path(__file__).parent / "static"


def _build():
    """A short fingerprint of the page, script and styles. It changes with every release, so an
    old copy of the app still open on a phone can tell it's out of date."""
    h = hashlib.sha256()
    for f in ("index.html", "app.js", "app.css"):
        h.update((STATIC / f).read_bytes())
    return h.hexdigest()[:12]


BUILD = _build()
# The page names its script and styles with the build, so a browser never mixes old and new files.
INDEX_HTML = ((STATIC / "index.html").read_text()
              .replace('href="/static/app.css"', f'href="/static/app.css?v={BUILD}"')
              .replace('src="/static/app.js"', f'src="/static/app.js?v={BUILD}"')
              .replace("<head>", f'<head>\n<meta name="build" content="{BUILD}">', 1))
BACKUP_DIR = os.environ.get("BACKUP_DIR", "data/backups")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_BODY = 6 * 1024 * 1024
MONEY = 1_000_000_000  # $10M in cents, a sanity cap on every amount
CARD_COLORS = ("blue", "green", "teal", "purple", "orange", "pink", "gold", "gray", "indigo", "olive", "brown", "sky", "mint", "rose", "plum")   # named card colors, light and dark in app.css

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def _backup_loop():
    while True:
        try:
            if not (Path(BACKUP_DIR) / f"budget-{date.today().isoformat()}.db").exists():
                conn = db.connect()
                db.backup(conn, BACKUP_DIR)
                conn.close()
        except Exception as e:  # keep the app up; the README says to check the backup folder
            print(f"backup failed: {e}", flush=True)
        time.sleep(3600)


@asynccontextmanager
async def lifespan(app):
    auth.check_config()
    db.load_key()
    if not db.encrypted():
        print("\n  Note: the database isn't encrypted (no BUDGET_KEY_FILE set).\n", flush=True)
    conn = db.init(backup_dir=BACKUP_DIR or None)
    mail.load(conn)
    if db.user_count(conn) == 0:
        # Whoever reaches the page first must also see this log, so a stranger can't claim the app.
        auth.SETUP_CODE = auth.new_setup_code()
        print(f"\n  No users yet. Open the app and use this setup code: {auth.SETUP_CODE}\n", flush=True)
    conn.close()
    if BACKUP_DIR:
        threading.Thread(target=_backup_loop, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1024)   # the script and styles shrink to about a quarter


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD"):
        # JSON-only writes force a CORS preflight, and the Origin check blocks other sites.
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": "Send JSON."}, status_code=415)
        origin = request.headers.get("origin")
        if origin and urlparse(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return JSONResponse({"detail": "Upload is too large."}, status_code=413)
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"   # a private app: keep it out of search results
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Build"] = BUILD
    else:
        # The page, script and styles: browsers may keep a copy but must check it's current
        # (a cheap 304), so an update shows up on the next load instead of whenever.
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def ctx(request: Request):
    conn = db.connect()
    try:
        user = auth.current_user(request, conn)
        if user is None:
            raise HTTPException(401, "Please log in.")
        request.state.user = user
        if (request.method not in ("GET", "HEAD") and not user["is_admin"] and not user["can_edit"]
                and request.url.path not in SELF_SERVICE):
            raise HTTPException(403, "You have view-only access. Ask an admin if you need to make changes.")
        yield conn, user["household_id"]
    finally:
        conn.close()


# What a view-only person may still change: their own look, name, icon and password.
SELF_SERVICE = {"/api/me/prefs", "/api/password", "/api/me/delete", "/api/me/email", "/api/me/two-step/start",
                "/api/me/two-step/confirm", "/api/me/two-step/off", "/api/me/two-step/codes"}
ROLES = ("admin", "editor", "viewer")


def role_of(u):
    return "admin" if u["is_admin"] else ("editor" if u["can_edit"] else "viewer")


def admin_ctx(request: Request, c=Depends(ctx)):
    if not request.state.user["is_admin"]:
        raise HTTPException(403, "Only an admin can do that.")
    return c


# ---------- models (amounts are cents) ----------
Name = Annotated[str, Field(min_length=1, max_length=60)]
Cents = Annotated[int, Field(ge=0, le=MONEY)]


class AccountIn(BaseModel):
    name: Name
    kind: Literal["credit", "checking", "cash", "emergency", "hysa"]
    csv_negative_is_spend: bool = True
    color: Optional[Literal[CARD_COLORS]] = None   # None follows the theme
    balance: Cents = 0                              # savings accounts only
    goal: Cents = 0
    credit_limit: Cents = 0                         # credit cards only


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
    anchor: Optional[str] = None
    varies: bool = False   # the amount changes check to check, so forecasts treat it as an estimate
    hourly_rate: Cents = 0                                  # paid by the hour: cents an hour
    shift_hours: int = Field(default=0, ge=0, le=2400)      # usual hours a shift, hundredths
    keep_pct: int = Field(default=0, ge=0, le=10000)        # share kept after taxes; 0 = not known

    @field_validator("anchor")
    @classmethod
    def iso(cls, v):
        if v is not None:
            date.fromisoformat(v)
        return v


class PayInIn(BaseModel):
    income_id: int
    payday: str
    amount: int = Field(gt=0, le=MONEY)      # take-home that landed
    make_usual: bool = False                  # fixed pay: this is the new usual paycheck

    @field_validator("payday")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class PayUndoIn(BaseModel):
    log_id: int
    income_id: int
    prev_amount: int = Field(ge=0, le=MONEY)
    prev_keep: int = Field(ge=0, le=10000)


class PaycheckIn(BaseModel):
    income_id: int
    payday: str
    shifts: list[Annotated[int, Field(ge=0, le=2400)]] = Field(max_length=31)   # each day's hours, hundredths

    @field_validator("payday")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class IncomeLogIn(BaseModel):
    date: str
    amount: int = Field(gt=0, le=MONEY)
    source: str = Field(default="", max_length=60)

    @field_validator("date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class GoalIn(BaseModel):
    name: Name
    target: Cents
    saved: Cents = 0
    due: Optional[str] = None

    @field_validator("due")
    @classmethod
    def ym(cls, v):
        if v is not None and not MONTH_RE.match(v):
            raise ValueError("due must look like 2027-06")
        return v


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
    date: str
    amount: int = Field(ge=-MONEY, le=MONEY)   # negative sets up a starting balance
    note: str = Field(default="", max_length=60)
    from_id: Optional[int] = None   # a savings account it came out of; None is checking

    @field_validator("date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class SubIn(BaseModel):
    name: Name
    amount: int = Field(ge=-MONEY, le=MONEY)
    every: Literal["week", "month", "quarter", "year"] = "month"
    start_date: str
    account_id: int
    category_id: Optional[int] = None
    active: bool = True

    @field_validator("start_date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class BillIn(BaseModel):
    name: Name
    amount: Cents
    due_day: int = Field(ge=1, le=31)
    account_id: int


class TransactionIn(BaseModel):
    date: str
    description: str = Field(min_length=1, max_length=120)
    amount: int = Field(ge=-MONEY, le=MONEY)
    account_id: int
    category_id: Optional[int] = None
    budget_month: Optional[str] = None   # count it in this month instead of its date's month

    @field_validator("budget_month")
    @classmethod
    def ym(cls, v):
        if v is not None and not MONTH_RE.match(v):
            raise ValueError("budget_month must look like 2026-12")
        return v

    @field_validator("date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class SettingsIn(BaseModel):
    plan: Cents
    # older fields, kept so older pages can still save; savings live on accounts now
    emergency: Cents = 0
    savings: Cents = 0
    goal_emergency: Cents = 0
    goal_savings: Cents = 0


CURRENCIES = ("USD", "CAD", "EUR", "GBP", "AUD", "NZD", "MXN", "JPY", "CHF", "SEK")


class BudgetPrefsIn(BaseModel):
    currency: Literal[CURRENCIES]
    warn_at: int = Field(ge=50, le=100)


class MonthIn(BaseModel):
    paycheck1: Optional[int] = Field(default=None, ge=0, le=MONEY)
    paycheck2: Optional[int] = Field(default=None, ge=0, le=MONEY)
    checking_start: Optional[int] = Field(default=None, ge=-MONEY, le=MONEY)


class ImportIn(BaseModel):
    account_id: int
    csv: str = Field(max_length=5 * 1024 * 1024)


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
    "goals": (GoalIn, {}, True),
    "debts": (DebtIn, {}, True),
    "assets": (AssetIn, {}, True),
    "retirement": (RetirementIn, {}, True),
}
Kind = Literal["accounts", "categories", "rules", "bills", "transactions", "subscriptions", "payments",
               "incomes", "goals", "debts", "assets", "retirement", "income_log"]
# A purchase counts in its budget month: the month it was moved to, or else its date's month.
BM = "COALESCE(budget_month, substr(date, 1, 7))"


def _rows(conn, sql, *args):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _owned(conn, table, row_id, hh):
    if row_id is None:
        return
    if not conn.execute(f"SELECT 1 FROM {table} WHERE id = ? AND household_id = ?", (row_id, hh)).fetchone():
        raise HTTPException(404, "That item wasn't found. Reload the page and try again.")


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
    if kind == "payments" and data.get("from_id"):
        src = conn.execute("SELECT kind FROM accounts WHERE id = ?", (data["from_id"],)).fetchone()[0]
        if src == "credit" or data["from_id"] == data["account_id"]:
            raise HTTPException(422, "A card can only be paid from checking, cash or savings.")
    return data


def _month(month):
    if not MONTH_RE.match(month or ""):
        raise HTTPException(422, "Something went wrong. Try refreshing the page.")
    return month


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


def _password_mode():
    if auth.MODE != "password":
        raise HTTPException(404, "Passwords are handled by Cloudflare Access here.")


def _user_out(conn, u):
    hh = conn.execute("SELECT name FROM households WHERE id = ?", (u["household_id"],)).fetchone()["name"]
    return {"username": u["username"], "is_admin": bool(u["is_admin"]), "role": role_of(u), "household": hh,
            "prefs": _prefs(u), "email": u["email"] or "", "two_step": bool(u["totp_on"]), "email_on": mail.enabled()}


# Only fixed choices, each checked for contrast in light and dark (tests/test_look.py), so nobody
# can pick a combination that makes the page unreadable and lock themselves out of fixing it.
THEMES = ("system", "light", "dark")
ACCENTS = ("blue", "green", "teal", "purple", "orange", "pink")
TEXT_SIZES = ("normal", "large")
ICONS = ("accent",) + ACCENTS + ("gray",)   # profile icon color; "accent" follows the accent color
SURFACES = ("graphite", "stone", "slate", "sandstone", "granite", "marble", "basalt")
DENSITY = ("comfortable", "compact")
MOTION = ("system", "reduce")
START = ("overview", "purchases", "bills", "subscriptions", "reports")
DEFAULT_PREFS = {"theme": "system", "accent": "green", "surface": "graphite", "text": "normal", "name": "", "icon": "accent",
                 "density": "comfortable", "motion": "system", "start": "overview", "cents": True,
                 "privacy": False, "card": 0, "tools": None}
TOOLS = ("goals", "debt", "net", "retire")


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


@app.get("/api/session")
def session(request: Request):
    conn = db.connect()
    try:
        out = {"mode": auth.MODE, "setup_needed": db.user_count(conn) == 0, "user": None, "error": None, "build": BUILD,
               "email_reset": auth.MODE == "password" and mail.reset_ready()}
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


@app.post("/api/setup")
def setup(body: SetupIn, request: Request, response: Response):
    conn = db.connect()
    try:
        if db.user_count(conn) > 0:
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
            auth.check_new_password(body.password)
            pw_hash = auth.hash_password(body.password)
        uid = db.add_user(conn, username, body.household.strip(), pw_hash, is_admin=True)
        if body.name.strip():
            conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps({**DEFAULT_PREFS, "name": " ".join(body.name.split())}), uid))
            conn.commit()
        auth.SETUP_CODE = None
        if auth.MODE == "password":
            auth.set_cookie(response, request, auth.create_session(conn, uid))
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    _password_mode()
    conn = db.connect()
    try:
        ip, agent = auth.client_ip(request), request.headers.get("user-agent", "")
        try:
            user = auth.login(conn, body.username, body.password, ip, agent)
        except HTTPException as e:
            if getattr(e, "just_locked", False):
                _alert(e.user, "Your budget account was locked",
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


@app.post("/api/login/code")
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
        ok = auth.totp_ok(user["totp_secret"], body.code, user["id"])
        if not ok:
            left = auth.use_backup_code(user["backup_codes"], body.code)
            if left is not None:
                conn.execute("UPDATE users SET backup_codes = ? WHERE id = ?", (json.dumps(left), user["id"]))
                conn.commit()
                ok = True
                if len(left) <= 2:
                    _alert(user, "You're almost out of backup codes", f"You have {len(left)} backup codes left for two-step sign-in. "
                           "Make new ones in Settings, Account info.")
        if not ok:
            if auth.failed(conn, user["username"], user["id"], ip, agent):
                _alert(user, "Your budget account was locked", "Someone had your password but typed wrong two-step codes several times, "
                       "so your account is locked for a while. If that wasn't you, change your password right away.")
            raise HTTPException(401, "That code didn't work. Check the app and try again.")
        auth.end_ticket(body.ticket)
        auth.record(conn, user["username"], user["id"], ip, agent, 1)
        auth.set_cookie(response, request, auth.create_session(conn, user["id"]))
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/logout")
def logout(request: Request, response: Response):
    conn = db.connect()
    try:
        auth.end_session(conn, request.cookies.get(auth.COOKIE))
    finally:
        conn.close()
    auth.clear_cookie(response, request)
    return {"ok": True}


@app.post("/api/password")
def change_password(body: PasswordIn, request: Request, c=Depends(ctx)):
    _password_mode()
    conn, _ = c
    me = request.state.user
    if not auth.verify_password(body.current, me["password_hash"]):
        raise HTTPException(403, "Your current password is wrong.")
    auth.check_new_password(body.new)
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(body.new), me["id"]))
    auth.end_other_sessions(conn, me["id"], request.cookies.get(auth.COOKIE))
    _alert(me, "Your budget password was changed", "The password for your budget account was just changed. "
           "If that wasn't you, ask your admin to reset it right away.")
    return {"ok": True}


# ---------- email: your address, password reset links, security alerts ----------
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
RESET_SECONDS = 30 * 60


def _alert(user, subject, body):
    """A security email to someone, if they gave an address and email is set up."""
    if user is not None and user["email"]:
        mail.send(user["email"], subject, body + "\n\nThis is an automatic message from your budget app.")


class EmailIn(BaseModel):
    email: str = Field(default="", max_length=254)


@app.put("/api/me/email")
def set_my_email(body: EmailIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    email = body.email.strip()
    if email and not EMAIL_RE.match(email):
        raise HTTPException(422, "That doesn't look like an email address.")
    conn.execute("UPDATE users SET email = ? WHERE id = ?", (email or None, request.state.user["id"]))
    conn.commit()
    return {"email": email}


class ForgotIn(BaseModel):
    who: str = Field(min_length=1, max_length=254)


@app.post("/api/password/forgot")
def forgot_password(body: ForgotIn, request: Request):
    """Email a one-time reset link. The answer is the same whether or not the account exists
    or has an email, so this can't be used to find out who has an account."""
    _password_mode()
    done = {"message": "If that account has an email address, a reset link is on its way. It works for 30 minutes."}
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
        user = conn.execute("SELECT * FROM users WHERE username = ? OR lower(email) = ?", (who, who)).fetchone()
        if user is None or not user["email"] or not user["password_hash"]:
            return done
        recent = conn.execute("SELECT COUNT(*) FROM password_resets WHERE user_id = ? AND expires_at > ?",
                              (user["id"], now + RESET_SECONDS - 300)).fetchone()[0]
        if recent:
            return done
        token = secrets.token_urlsafe(32)
        conn.execute("INSERT INTO password_resets (token_hash, user_id, expires_at) VALUES (?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), user["id"], now + RESET_SECONDS))
        conn.commit()
        mail.send(user["email"], "Reset your budget password",
                  "Someone asked to reset the password for your budget account (" + user["username"] + ").\n\n"
                  "To choose a new password, open this link within 30 minutes:\n" + mail.app_url() + "/?reset=" + token + "\n\n"
                  "If you didn't ask for this, ignore this email. Your password stays the same.")
        return done
    finally:
        conn.close()


class ResetLinkIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    password: str = Field(max_length=auth.MAX_PASSWORD)


@app.post("/api/password/reset")
def reset_password(body: ResetLinkIn, request: Request):
    _password_mode()
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM password_resets WHERE token_hash = ?", (hashlib.sha256(body.token.encode()).hexdigest(),)).fetchone()
        if row is None or row["used"] or row["expires_at"] < time.time():
            raise HTTPException(400, "That reset link has expired or was already used. Ask for a new one.")
        auth.check_new_password(body.password)
        user = conn.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone()
        with conn:
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(body.password), user["id"]))
            conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ?", (user["id"],))   # every older link dies too
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        auth.record(conn, user["username"], user["id"], auth.client_ip(request), "password reset by email", 2)   # clears a lock
        _alert(user, "Your budget password was changed", "Your password was just reset with an email link. "
               "If that wasn't you, ask your admin to reset it right away.")
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/admin/email")
def email_status(c=Depends(admin_ctx)):
    """Where email stands. The saved password never comes back to the browser."""
    host = mail._env("SMTP_HOST")
    provider = next((k for k, v in mail.PROVIDERS.items() if v[0] == host), "other" if host else None)
    return {"enabled": mail.enabled(), "reset_ready": mail.reset_ready(), "app_url": mail.app_url(), "source": mail.source(),
            "provider": provider, "address": mail._env("SMTP_FROM") or mail._env("SMTP_USER"), "host": host,
            "port": int(mail._env("SMTP_PORT", "587") or 587), "security": mail._env("SMTP_SECURITY", "starttls"),
            "encrypted": db.encrypted()}


class EmailSetupIn(BaseModel):
    provider: Literal["gmail", "icloud", "yahoo", "other"]
    address: str = Field(max_length=254)
    password: str = Field(default="", max_length=200)   # blank keeps the saved one
    host: str = Field(default="", max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal["starttls", "ssl", "none"] = "starttls"
    app_url: str = Field(default="", max_length=200)


@app.put("/api/admin/email")
def email_setup(body: EmailSetupIn, request: Request, c=Depends(admin_ctx)):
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
    else:
        host, port, sec = mail.PROVIDERS[body.provider]
    password = body.password or mail._saved.get("SMTP_PASSWORD", "")
    if not password:
        raise HTTPException(422, "Type the app password for that email account.")
    app_url = body.app_url.strip().rstrip("/")
    if app_url and not APP_URL_RE.fullmatch(app_url):
        raise HTTPException(422, "The app address should look like https://budget.example.com.")
    settings = {"SMTP_HOST": host, "SMTP_PORT": str(port), "SMTP_SECURITY": sec, "SMTP_USER": address,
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


@app.delete("/api/admin/email")
def email_off(c=Depends(admin_ctx)):
    conn, _ = c
    if mail.source() == "env":
        raise HTTPException(409, "Email is set in the server's .env file. Change it there.")
    with conn:
        conn.execute("DELETE FROM server_settings WHERE key LIKE 'SMTP_%' OR key = 'APP_URL'")
    mail.load(conn)
    return {"ok": True}


@app.post("/api/admin/email/test")
def email_test(request: Request, c=Depends(admin_ctx)):
    me = request.state.user
    if not mail.enabled():
        raise HTTPException(409, "Email isn't set up on this server yet.")
    if not me["email"]:
        raise HTTPException(409, "Add your email address in Account info first.")
    try:
        mail.send(me["email"], "Budget app test email", "Email from your budget app works.", wait=True)
    except Exception:
        raise HTTPException(502, "The email server didn't accept it. Check the SMTP settings on the server.")
    return {"ok": True}


@app.put("/api/me/prefs")
def put_prefs(body: PrefsIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(body.model_dump()), request.state.user["id"]))
    conn.commit()
    return body.model_dump()


@app.get("/api/admin/users")
def admin_users(c=Depends(admin_ctx)):
    conn, _ = c
    users = _rows(conn, "SELECT u.id, u.username, u.is_admin, u.can_edit, u.prefs, h.name AS household FROM users u "
                        "JOIN households h ON h.id = u.household_id ORDER BY h.name, u.username")
    now = int(time.time())
    for u in users:
        p = _prefs(u)
        u["role"], u["name"], u["icon"] = role_of(u), p["name"], p["icon"]
        u["two_step"] = bool(conn.execute("SELECT totp_on FROM users WHERE id = ?", (u["id"],)).fetchone()[0])
        until = auth.locked_until(conn, u["username"])
        u["locked_for"] = auth.how_long(until - now) if until > now else None
        del u["prefs"], u["can_edit"]
    households = [r[0] for r in conn.execute("SELECT name FROM households ORDER BY name")]
    return {"users": users, "households": households}


@app.post("/api/admin/users/{user_id}/unlock")
def admin_unlock(user_id: int, request: Request, c=Depends(admin_ctx)):
    """Clear a lock from too many wrong tries."""
    conn, _ = c
    row = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such user.")
    auth.record(conn, row["username"], row["id"], auth.client_ip(request), "unlocked by an admin", 2)
    return {"ok": True}


# ---------- two-step sign-in: set up, backup codes, turn off ----------
class TwoStepCodeIn(BaseModel):
    code: str = Field(max_length=20)


class TwoStepPasswordIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)


@app.post("/api/me/two-step/start")
def two_step_start(request: Request, c=Depends(ctx)):
    """A new secret for the authenticator app (not on until a code confirms it)."""
    _password_mode()
    conn, _ = c
    me = request.state.user
    if me["totp_on"]:
        raise HTTPException(409, "Two-step sign-in is already on.")
    secret = auth.totp_secret()
    conn.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, me["id"]))
    conn.commit()
    uri = auth.otpauth_uri(secret, me["username"])
    import segno
    qr = segno.make(uri, error="m")
    return {"secret": secret, "uri": uri, "qr": ["".join("1" if x else "0" for x in row) for row in qr.matrix]}


@app.post("/api/me/two-step/confirm")
def two_step_confirm(body: TwoStepCodeIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    me = request.state.user
    if me["totp_on"] or not me["totp_secret"]:
        raise HTTPException(409, "Start setting up two-step sign-in first.")
    if not auth.totp_ok(me["totp_secret"], body.code, me["id"]):
        raise HTTPException(422, "That code didn't match. Check the time on your phone and try the newest code.")
    codes, hashes = auth.new_backup_codes()
    conn.execute("UPDATE users SET totp_on = 1, backup_codes = ? WHERE id = ?", (json.dumps(hashes), me["id"]))
    conn.commit()
    _alert(me, "Two-step sign-in is on", "Two-step sign-in was just turned on for your budget account. If that wasn't you, tell your admin.")
    return {"backup_codes": codes}


@app.post("/api/me/two-step/codes")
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


@app.post("/api/me/two-step/off")
def two_step_off(body: TwoStepPasswordIn, request: Request, c=Depends(ctx)):
    conn, _ = c
    me = request.state.user
    if not auth.verify_password(body.password, me["password_hash"]):
        raise HTTPException(403, "Your password is wrong.")
    conn.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, backup_codes = NULL WHERE id = ?", (me["id"],))
    conn.commit()
    _alert(me, "Two-step sign-in is off", "Two-step sign-in was just turned off for your budget account. If that wasn't you, change your password.")
    return {"ok": True}


@app.post("/api/admin/users/{user_id}/two-step-off")
def admin_two_step_off(user_id: int, c=Depends(admin_ctx)):
    """For someone who lost their phone and their backup codes."""
    conn, _ = c
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such user.")
    conn.execute("UPDATE users SET totp_on = 0, totp_secret = NULL, backup_codes = NULL WHERE id = ?", (user_id,))
    conn.commit()
    _alert(row, "Two-step sign-in is off", "An admin turned off two-step sign-in for your budget account. You can turn it back on in Settings.")
    return {"ok": True}


@app.get("/api/me/signins")
def my_signins(request: Request, c=Depends(ctx)):
    """Your last 10 sign-in tries, good and bad, so you'd notice someone guessing."""
    conn, _ = c
    me = request.state.user
    rows = _rows(conn, "SELECT result, ip, agent, at FROM login_events WHERE username = ? ORDER BY id DESC LIMIT 10", me["username"])
    return {"signins": rows}


@app.post("/api/admin/users", status_code=201)
def admin_add_user(body: NewUserIn, c=Depends(admin_ctx)):
    conn, _ = c
    username = body.username.strip().lower()
    auth.check_username(username)
    pw_hash = None
    if auth.MODE == "password":
        auth.check_new_password(body.password)
        pw_hash = auth.hash_password(body.password)
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise HTTPException(409, "That username is taken.")
    role = body.role or ("admin" if body.is_admin else "editor")
    return {"id": db.add_user(conn, username, body.household.strip(), pw_hash, role == "admin", role != "viewer")}


@app.put("/api/admin/users/{user_id}/role")
def admin_set_role(user_id: int, body: RoleIn, request: Request, c=Depends(admin_ctx)):
    conn, _ = c
    if user_id == request.state.user["id"]:
        raise HTTPException(409, "You can't change your own access. Another admin can.")
    cur = conn.execute("UPDATE users SET is_admin = ?, can_edit = ? WHERE id = ?",
                       (int(body.role == "admin"), int(body.role != "viewer"), user_id))
    conn.commit()
    if not cur.rowcount:
        raise HTTPException(404, "No such user.")
    return {"ok": True}


@app.put("/api/admin/users/{user_id}/password")
def admin_reset_password(user_id: int, body: ResetIn, c=Depends(admin_ctx)):
    _password_mode()
    conn, _ = c
    auth.check_new_password(body.password)
    cur = conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(body.password), user_id))
    if not cur.rowcount:
        raise HTTPException(404, "No such user.")
    auth.end_other_sessions(conn, user_id)  # sign them out everywhere
    return {"ok": True}


@app.delete("/api/admin/users/{user_id}")
def admin_remove_user(user_id: int, request: Request, c=Depends(admin_ctx)):
    conn, _ = c
    if user_id == request.state.user["id"]:
        raise HTTPException(409, "You can't remove yourself.")
    cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    if not cur.rowcount:
        raise HTTPException(404, "No such user.")
    return {"ok": True}


# ---------- routes ----------
@app.get("/")
def index():
    return HTMLResponse(INDEX_HTML)


# Phones and browsers also ask for icons at these fixed addresses, whatever the page says.
@app.get("/apple-touch-icon.png")
@app.get("/apple-touch-icon-precomposed.png")
def touch_icon():
    return FileResponse(STATIC / "icon-180.png", media_type="image/png")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC / "favicon.ico", media_type="image/x-icon")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/api/state")
def state(request: Request, month: Optional[str] = None, c=Depends(ctx)):
    conn, hh = c
    month = _month(month or date.today().strftime("%Y-%m"))
    accounts = _rows(conn, "SELECT * FROM accounts WHERE household_id = ? ORDER BY position, id", hh)
    categories = _rows(conn, "SELECT * FROM categories WHERE household_id = ? ORDER BY position, id", hh)
    rules = _rows(conn, "SELECT * FROM rules WHERE household_id = ? ORDER BY position, id", hh)
    bills = _rows(conn, "SELECT * FROM bills WHERE household_id = ? ORDER BY position, id", hh)
    today = date.today()
    subs.post_charges(conn, hh, month, today)    # this month's subscription charges become purchases
    sub_list = _rows(conn, "SELECT * FROM subscriptions WHERE household_id = ? ORDER BY position, id", hh)
    for sb in sub_list:
        nxt = subs.next_charge(sb, today) if sb["active"] else None
        sb["next_date"] = nxt.isoformat() if nxt else None
        sb["per_month"] = subs.per_month(sb)
        sb.pop("household_id")
    txs = _rows(conn, "SELECT id, account_id, date, description, amount, category_id, budget_month, split_id FROM transactions "
                      f"WHERE household_id = ? AND {BM} = ? ORDER BY date, id", hh, month)
    # Store names typed in the last 120 days, most used first, for the add form's suggestions.
    stores = [r[0] for r in conn.execute(
        "SELECT description FROM transactions WHERE household_id = ? AND date >= date('now', '-120 days') "
        "GROUP BY description ORDER BY COUNT(*) DESC, MAX(date) DESC LIMIT 200", (hh,))]
    settings = dict(conn.execute("SELECT * FROM settings WHERE household_id = ?", (hh,)).fetchone())
    mrow = conn.execute("SELECT paycheck1, paycheck2, checking_start FROM months "
                        "WHERE household_id = ? AND month = ?", (hh, month)).fetchone()
    carry = None if mrow else _carry(conn, hh, month, categories, rules, accounts, bills, settings)
    mrow = dict(mrow) if mrow else {"paycheck1": None, "paycheck2": None, "checking_start": None}
    # Rollover: categories that carry money between months get last month's leftover (or
    # overspending) added to this month's limit. The editable limits stay as they are.
    roll = _rollover(conn, hh, month, categories, rules, accounts, bills, settings)
    effective = [dict(c, monthly_limit=c["monthly_limit"] + roll.get(c["id"], 0)) for c in categories]
    received = _rows(conn, "SELECT id, date, amount, source FROM income_log WHERE household_id = ? AND date LIKE ? ORDER BY date, id", hh, month + "-%")
    overview = budget.compute(month, date.today(), effective, rules, accounts, txs, bills, mrow, settings,
                              _marks(conn, hh, month), extra_income=sum(r["amount"] for r in received))
    overview["received"] = received
    overview["rollover"] = {str(k): v for k, v in roll.items()}
    overview["cards"] = _cards(conn, hh, month, accounts, bills, overview)
    for tx in txs:
        tx["auto_category_id"] = overview["tx_category"][tx["id"]]
    del overview["tx_category"]
    for r in (accounts, categories, rules, bills):
        for x in r:
            x.pop("household_id", None)
    settings.pop("household_id")
    return {"user": request.state.user["username"], "month": month, "today": date.today().isoformat(), "accounts": accounts, "categories": categories,
            "rules": rules, "bills": bills, "stores": stores, "transactions": txs, "settings": settings, "month_values": mrow,
            "overview": overview, "carry": carry, "subscriptions": sub_list, **_plan(conn, hh, month, accounts, bills, sub_list, settings, overview)}


def _plan(conn, hh, month, accounts, bills, sub_list, settings, overview):
    """Income, goals, debts, assets, the checking forecast and net worth history."""
    lists = {k: _rows(conn, f"SELECT * FROM {k} WHERE household_id = ? ORDER BY position, id", hh)
             for k in ("incomes", "goals", "debts", "assets", "retirement")}
    for rows in lists.values():
        for r in rows:
            r.pop("household_id", None)
    # hourly pay: hours typed in for a payday turn into that paycheck's estimate
    inc_by_id = {i["id"]: i for i in lists["incomes"]}
    for i in lists["incomes"]:
        i["keep"] = plan.keep_share(i)
    estimates = {}
    for pc in _rows(conn, "SELECT income_id, payday, shifts FROM paychecks WHERE household_id = ?", hh):
        inc = inc_by_id.get(pc["income_id"])
        if inc and inc["hourly_rate"]:
            pc["shifts"] = json.loads(pc["shifts"])
            estimates[(inc["id"], pc["payday"])] = {**pc, **plan.hourly_estimate(inc, pc["shifts"])}
    today = date.today()
    kinds = {a["id"]: a["kind"] for a in accounts}
    fc = None
    if settings.get("checking_now") is not None:
        asof = date.fromisoformat(settings["checking_asof"]) if settings.get("checking_asof") else today
        asof = min(asof, today)   # from the day it was typed through 30 days past today
        fc = plan.forecast(settings["checking_now"], asof, lists["incomes"], bills, sub_list, kinds, days=(today - asof).days + 30,
                           amounts={k: v["net"] for k, v in estimates.items()})
        fc["as_of"] = asof.isoformat()
    # net worth: savings, checking and other things owned, minus debts and what's on the cards
    owned = (sum(a["balance"] for a in accounts if a["kind"] in db.SAVINGS_KINDS) + (settings.get("checking_now") or 0)
             + sum(a["value"] for a in lists["assets"]) + sum(r["balance"] for r in lists["retirement"]))
    owed = sum(d["balance"] for d in lists["debts"]) + sum(max(0, c["owed"]) for c in overview.get("cards", []))
    this = today.strftime("%Y-%m")
    if month == this:
        conn.execute("INSERT INTO networth (household_id, month, assets, debts) VALUES (?,?,?,?) "
                     "ON CONFLICT(household_id, month) DO UPDATE SET assets = excluded.assets, debts = excluded.debts",
                     (hh, this, owned, owed))
        conn.commit()
    history = _rows(conn, "SELECT month, assets, debts FROM networth WHERE household_id = ? ORDER BY month", hh)[-24:]
    # paydays from the last 10 days (across months) that haven't been logged: the payday check-in
    first = today - timedelta(days=10)
    logged = {(r[0], r[1]) for r in conn.execute("SELECT source, date FROM income_log WHERE household_id = ? AND date >= ?", (hh, first.isoformat()))}
    due = []
    for i in lists["incomes"]:
        for mo in {first.strftime("%Y-%m"), today.strftime("%Y-%m")}:
            for d in plan.paydays(i, mo):
                if first <= d <= today and (i["name"], d.isoformat()) not in logged:
                    est = estimates.get((i["id"], d.isoformat()))
                    due.append({"name": i["name"], "income_id": i["id"], "date": d.isoformat(), "amount": est["net"] if est else i["amount"], "estimate": est})
    due.sort(key=lambda p: p["date"])
    pays = []
    for i in lists["incomes"]:
        for d in plan.paydays(i, month):
            est = estimates.get((i["id"], d.isoformat()))
            pays.append({"name": i["name"], "income_id": i["id"], "date": d.isoformat(), "amount": est["net"] if est else i["amount"], "estimate": est})
    return {**lists, "forecast": fc, "networth": {"assets": owned, "debts": owed, "history": history},
            "retire": plan.retirement(lists["retirement"], settings),
            "paydays": sorted(pays, key=lambda p: p["date"]), "pay_due": due}


def _marks(conn, hh, month):
    return {r[0]: bool(r[1]) for r in conn.execute(
        "SELECT bill_id, paid FROM bill_marks WHERE household_id = ? AND month = ?", (hh, month))}


def _prev_month(month):
    y, m = map(int, month.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _carry(conn, hh, month, categories, rules, accounts, bills, settings):
    """Suggested starting numbers for a month nobody has touched yet, taken from the month
    before: the same paychecks, and checking where last month's math says it ended up.
    None when there's nothing to go on, or the month is still in the future."""
    if month > date.today().strftime("%Y-%m"):
        return None
    prev = _prev_month(month)
    prow = conn.execute("SELECT paycheck1, paycheck2, checking_start FROM months "
                        "WHERE household_id = ? AND month = ?", (hh, prev)).fetchone()
    if not prow or all(v is None for v in tuple(prow)):
        return None
    txs = _rows(conn, "SELECT id, account_id, date, description, amount, category_id, budget_month FROM transactions "
                      f"WHERE household_id = ? AND {BM} = ?", hh, prev)
    last = budget.compute(prev, date.today(), categories, rules, accounts, txs, bills, dict(prow), settings,
                          _marks(conn, hh, prev))
    return {"from": prev, "paycheck1": prow["paycheck1"], "paycheck2": prow["paycheck2"],
            "checking_start": last["checking_after"]}


@app.put("/api/settings")
def put_settings(body: SettingsIn, c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET plan = ? WHERE household_id = ?", (body.plan, hh))   # savings balances live on accounts now
    conn.commit()
    return {"ok": True}


@app.get("/api/reports")
def reports(month: Optional[str] = None, span: int = 6, c=Depends(ctx)):
    """Month-by-month totals for the Reports tab: the `span` months ending with `month`.
    Limits and bills are today's, since older ones aren't kept."""
    conn, hh = c
    if span not in (3, 6, 9, 12):
        raise HTTPException(422, "Something went wrong. Try refreshing the page.")
    end = _month(month or date.today().strftime("%Y-%m"))
    months = [end]
    while len(months) < span:
        months.insert(0, _prev_month(months[0]))
    accounts = _rows(conn, "SELECT * FROM accounts WHERE household_id = ?", hh)
    categories = _rows(conn, "SELECT * FROM categories WHERE household_id = ? ORDER BY position, id", hh)
    rules = _rows(conn, "SELECT * FROM rules WHERE household_id = ? ORDER BY position, id", hh)
    bills = _rows(conn, "SELECT * FROM bills WHERE household_id = ?", hh)
    settings = dict(conn.execute("SELECT * FROM settings WHERE household_id = ?", (hh,)).fetchone())
    rows = _rows(conn, f"SELECT id, account_id, date, description, amount, category_id, budget_month, {BM} AS bm "
                       f"FROM transactions WHERE household_id = ? AND {BM} >= ? AND {BM} <= ? ORDER BY date, id",
                 hh, months[0], end)
    pay = {r["month"]: (r["paycheck1"] or 0) + (r["paycheck2"] or 0) for r in conn.execute(
        "SELECT month, paycheck1, paycheck2 FROM months WHERE household_id = ? AND month >= ? AND month <= ?", (hh, months[0], end))}
    counting = {c["id"] for c in categories if c["counts"]}
    kinds = {a["id"]: a["kind"] for a in accounts}
    out, spending = [], {}   # spending: month -> purchases that count, with their category worked out
    for m in months:
        mine = [r for r in rows if r["bm"] == m]
        t = budget.compute(m, date.today(), categories, rules, accounts, mine,
                           bills, {"paycheck1": None, "paycheck2": None, "checking_start": None}, settings, _marks(conn, hh, m))
        spending[m] = [dict(r, category_id=t["tx_category"][r["id"]]) for r in mine
                       if (t["tx_category"][r["id"]] is None or t["tx_category"][r["id"]] in counting)
                       and kinds.get(r["account_id"]) not in db.SAVINGS_KINDS]   # paid from savings isn't spending
        out.append({"month": m, "spent": t["spent"], "budget": t["budget"], "take_home": pay.get(m, 0),
                    "purchases": sum(1 for r in rows if r["bm"] == m),
                    "by_account": _by_account(spending[m]),
                    "by_category": {str(b["id"]): b["spent"] for b in t["by_category"]},
                    "partial": t["day"] < t["days_in_month"]})
    # A closer look at the last month: where the money went, and how it compares with the same
    # point in the month before (fairer than a whole month while this one is still going).
    now, before = spending[end], spending.get(months[-2], []) if len(months) > 1 else []
    stores = {}
    for r in now:
        k = r["description"].strip().lower()
        s = stores.setdefault(k, {"name": r["description"].strip(), "total": 0, "count": 0})
        s["total"] += r["amount"]; s["count"] += 1
    today = date.today()
    day = today.day if end == today.strftime("%Y-%m") else 31
    detail = {
        "top_stores": sorted((s for s in stores.values() if s["total"] > 0), key=lambda s: -s["total"])[:5],
        "biggest": [{"date": r["date"], "name": r["description"], "amount": r["amount"]}
                    for r in sorted(now, key=lambda r: -r["amount"])[:3] if r["amount"] > 0],
        "day": day,
        "to_day": sum(r["amount"] for r in now if _day_in(r, end) <= day),
        "last_to_day": sum(r["amount"] for r in before if _day_in(r, months[-2] if len(months) > 1 else end) <= day),
    }
    return {"months": out, "today": today.isoformat(), "detail": detail,
            "accounts": [{"id": a["id"], "name": a["name"], "kind": a["kind"], "color": a.get("color")} for a in accounts],
            "categories": [{"id": c["id"], "name": c["name"], "limit": c["monthly_limit"]} for c in categories if c["counts"]]}


def _day_in(r, month):
    """Day of the month a purchase falls on within `month`: its own day, or the 1st when it was
    moved here from another month."""
    return int(r["date"][8:10]) if r["date"][:7] == month else 1


def _months_between(first, last, cap=36):
    out, m = [], last
    while m >= first and len(out) < cap:
        out.insert(0, m)
        m = _prev_month(m)
    return out


def _first_month(conn, hh, payments=True):
    row = conn.execute(f"SELECT MIN({BM}) FROM transactions WHERE household_id = ?", (hh,)).fetchone()
    if not payments:
        return row[0]
    pay = conn.execute("SELECT MIN(substr(date, 1, 7)) FROM payments WHERE household_id = ?", (hh,)).fetchone()
    found = [m for m in (row[0], pay[0]) if m]
    return min(found) if found else None


def _rollover(conn, hh, month, categories, rules, accounts, bills, settings):
    """{category_id: money carried into `month`} for categories with rollover on. Each month
    from the first one with purchases adds (limit - spent), so overspending carries as a minus."""
    rolling = [c for c in categories if c["rollover"] and c["counts"]]
    first = _first_month(conn, hh, payments=False)   # a card's starting balance isn't a month of spending
    if not rolling or not first or first >= month:
        return {}
    months = _months_between(first, _prev_month(month))
    rows = _rows(conn, f"SELECT id, account_id, date, description, amount, category_id, budget_month, {BM} AS bm "
                       f"FROM transactions WHERE household_id = ? AND {BM} >= ? AND {BM} < ?", hh, months[0], month)
    carry = {c["id"]: 0 for c in rolling}
    blank = {"paycheck1": None, "paycheck2": None, "checking_start": None}
    for m in months:
        t = budget.compute(m, date.today(), categories, rules, accounts, [r for r in rows if r["bm"] == m], bills, blank, settings, {})
        spent = {b["id"]: b["spent"] for b in t["by_category"]}
        for c in rolling:
            carry[c["id"]] += c["monthly_limit"] - spent.get(c["id"], 0)
    return carry


def _cards(conn, hh, month, accounts, bills, overview):
    """Each credit card's balance for `month`: what carried over from last month, what was
    charged (purchases and bills), what was paid, and what is still owed."""
    cards = [a for a in accounts if a["kind"] == "credit"]
    if not cards:
        return []
    first = _first_month(conn, hh) or month
    months = _months_between(min(first, month), month)
    charged = {(r[0], r[1]): r[2] for r in conn.execute(
        f"SELECT account_id, {BM}, SUM(amount) FROM transactions WHERE household_id = ? GROUP BY account_id, {BM}", (hh,))}
    paid = {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT account_id, substr(date, 1, 7), SUM(amount) FROM payments WHERE household_id = ? GROUP BY account_id, substr(date, 1, 7)", (hh,))}
    paid_now = {b["id"]: b["paid"] for b in overview["bills"]}   # this month's bills count once they're paid
    out = []
    for a in cards:
        bal = 0
        for m in months:
            card_bills = sum(b["amount"] for b in bills if b["account_id"] == a["id"] and (m != month or paid_now.get(b["id"])))
            charges = charged.get((a["id"], m), 0) + card_bills
            carried, bal = bal, bal + charges - paid.get((a["id"], m), 0)
        pays = _rows(conn, "SELECT id, date, amount, note, from_id FROM payments WHERE household_id = ? AND account_id = ? "
                           "AND date LIKE ? ORDER BY date, id", hh, a["id"], month + "-%")
        out.append({"account_id": a["id"], "name": a["name"], "carried": carried, "charges": charges,
                    "paid": sum(p["amount"] for p in pays), "owed": bal, "payments": pays})
    return out


def _by_account(rows):
    out = {}
    for r in rows:
        out[str(r["account_id"])] = out.get(str(r["account_id"]), 0) + r["amount"]
    return out


def _next_month(month):
    y, m = map(int, month.split("-"))
    return f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"


@app.put("/api/retire-prefs")
def put_retire_prefs(body: RetirePrefsIn, c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET ret_age = ?, ret_at = ?, ret_return = ? WHERE household_id = ?",
                 (body.ret_age, body.ret_at, body.ret_return, hh))
    conn.commit()
    return {"ok": True}


@app.put("/api/plan-prefs")
def put_plan_prefs(body: PlanPrefsIn, c=Depends(ctx)):
    """Checking right now (for the forecast) and the extra paid toward debt each month."""
    conn, hh = c
    conn.execute("UPDATE settings SET checking_now = ?, checking_asof = ?, debt_extra = ? WHERE household_id = ?",
                 (body.checking_now, date.today().isoformat() if body.checking_now is not None else None, body.debt_extra, hh))
    conn.commit()
    return {"ok": True}


@app.put("/api/budget-prefs")
def put_budget_prefs(body: BudgetPrefsIn, c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET currency = ?, warn_at = ? WHERE household_id = ?", (body.currency, body.warn_at, hh))
    conn.commit()
    return {"ok": True}


# ---------- deleting data: a month, all history, a whole household, your own login ----------
# Rows deleted here are overwritten in the file (secure_delete) and the file is compacted after the
# big ones. Daily backups are whole-server copies, so deleted data stays in them until they age out.
HISTORY = ("transactions", "payments", "income_log", "paychecks", "months", "bill_marks", "networth")
# Everything a household owns, children before parents, so foreign keys never block a delete.
HOUSEHOLD_TABLES = ("bill_marks", "transactions", "payments", "subscriptions", "bills", "rules", "paychecks",
                    "income_log", "incomes", "months", "settings", "retirement", "goals", "debts", "assets",
                    "networth", "categories", "accounts")


class MonthPick(BaseModel):
    month: str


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


@app.post("/api/data/remove-month")
def remove_month(body: MonthPick, c=Depends(ctx)):
    """One month's purchases, logged pay, hours, card payments, starting numbers and paid marks.
    Money that came out of savings goes back, the same as removing those one at a time."""
    conn, hh = c
    month = _month(body.month)
    with conn:
        for r in conn.execute(f"SELECT account_id, amount FROM transactions WHERE household_id = ? AND {BM} = ?", (hh, month)).fetchall():
            db.savings_effect(conn, hh, r[0], r[1], -1)
        for r in conn.execute("SELECT from_id, amount FROM payments WHERE household_id = ? AND from_id IS NOT NULL AND substr(date, 1, 7) = ?", (hh, month)).fetchall():
            db.savings_effect(conn, hh, r[0], r[1], -1)
        n = conn.execute(f"DELETE FROM transactions WHERE household_id = ? AND {BM} = ?", (hh, month)).rowcount
        conn.execute("DELETE FROM payments WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM income_log WHERE household_id = ? AND substr(date, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM paychecks WHERE household_id = ? AND substr(payday, 1, 7) = ?", (hh, month))
        conn.execute("DELETE FROM months WHERE household_id = ? AND month = ?", (hh, month))
        conn.execute("DELETE FROM bill_marks WHERE household_id = ? AND month = ?", (hh, month))
    return {"ok": True, "purchases": n}


@app.post("/api/data/start-over")
def start_over(body: Confirm, c=Depends(ctx)):
    """Every purchase and all history, gone. Pay, cards, categories, bills and the rest of the setup stay."""
    conn, hh = c
    _check_typed(conn, hh, body.confirm)
    with conn:
        for t in HISTORY:
            conn.execute(f"DELETE FROM {t} WHERE household_id = ?", (hh,))
        conn.execute("DELETE FROM sub_charges WHERE sub_id IN (SELECT id FROM subscriptions WHERE household_id = ?)", (hh,))
    _compact(conn)
    return {"ok": True}


@app.post("/api/admin/delete-household")
def delete_household(body: Confirm, request: Request, c=Depends(admin_ctx)):
    """This household and everyone in it. The last admin on a server with other households can't,
    since nobody would be left to run it."""
    conn, hh = c
    me = request.state.user
    _check_typed(conn, hh, body.confirm)
    _check_password(conn, me, body.password)
    others = conn.execute("SELECT COUNT(*) FROM households WHERE id != ?", (hh,)).fetchone()[0]
    admins_left = conn.execute("SELECT COUNT(*) FROM users WHERE is_admin = 1 AND household_id != ?", (hh,)).fetchone()[0]
    if others and not admins_left:
        raise HTTPException(409, "You\u2019re the only admin. Make someone in another household an admin first, so the server still has one.")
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
            conn.execute("UPDATE invites SET created_by = NULL WHERE created_by = ?", (uid,))
            conn.execute("UPDATE invites SET used_by = NULL WHERE used_by = ?", (uid,))
        conn.execute("DELETE FROM users WHERE household_id = ?", (hh,))
        conn.execute("DELETE FROM households WHERE id = ?", (hh,))
    _compact(conn)
    return {"ok": True}


@app.post("/api/me/delete")
def delete_me(body: Confirm, request: Request, c=Depends(ctx)):
    """Your own login. The household's budget stays for the others in it."""
    conn, hh = c
    me = request.state.user
    _check_password(conn, me, body.password)
    if conn.execute("SELECT COUNT(*) FROM users WHERE household_id = ? AND id != ?", (hh, me["id"])).fetchone()[0] == 0:
        raise HTTPException(409, "You\u2019re the only one in this household. Delete the household instead, under Settings, Your data.")
    if me["is_admin"] and conn.execute("SELECT COUNT(*) FROM users WHERE is_admin = 1 AND id != ?", (me["id"],)).fetchone()[0] == 0:
        raise HTTPException(409, "You\u2019re the only admin. Make someone else an admin first.")
    with conn:
        conn.execute("UPDATE invites SET created_by = NULL WHERE created_by = ?", (me["id"],))
        conn.execute("UPDATE invites SET used_by = NULL WHERE used_by = ?", (me["id"],))
        conn.execute("DELETE FROM users WHERE id = ?", (me["id"],))   # sessions, resets and sign-ins cascade
    return {"ok": True}


@app.get("/api/export")
def export(request: Request, c=Depends(ctx)):
    """Everything in your household as one JSON file, so your data is never stuck in here."""
    conn, hh = c
    out = {"app": "budget", "schema": db.SCHEMA_VERSION, "exported": date.today().isoformat(),
           "household": conn.execute("SELECT name FROM households WHERE id = ?", (hh,)).fetchone()[0]}
    for table in ("accounts", "categories", "rules", "bills", "bill_marks", "transactions", "months", "settings"):
        rows = _rows(conn, f"SELECT * FROM {table} WHERE household_id = ?", hh)
        for r in rows:
            r.pop("household_id", None)
        out[table] = rows
    out["people"] = [r[0] for r in conn.execute("SELECT username FROM users WHERE household_id = ? ORDER BY username", (hh,))]
    name = f"budget-export-{date.today().isoformat()}.json"
    return Response(json.dumps(out, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/api/me/sign-out-others")
def sign_out_others(request: Request, c=Depends(ctx)):
    conn, _ = c
    auth.end_other_sessions(conn, request.state.user["id"], request.cookies.get(auth.COOKIE))
    return {"ok": True}


@app.get("/api/admin/backups")
def admin_backups(c=Depends(admin_ctx)):
    files = sorted(Path(BACKUP_DIR).glob("budget-*.db")) if BACKUP_DIR else []
    plain = [f.name for f in Path(BACKUP_DIR).glob("*.db") if db.is_plaintext(f)] if BACKUP_DIR and db.encrypted() else []
    return {"enabled": bool(BACKUP_DIR), "count": len(files),
            "latest": files[-1].name[7:17] if files else None,
            "encrypted": db.encrypted(), "plain_copies": len(plain)}


@app.put("/api/months/{month}")
def put_month(month: str, body: MonthIn, c=Depends(ctx)):
    conn, hh = c
    d = body.model_dump()
    conn.execute("INSERT INTO months (household_id, month, paycheck1, paycheck2, checking_start) "
                 "VALUES (?,?,?,?,?) ON CONFLICT(household_id, month) DO UPDATE SET "
                 "paycheck1 = excluded.paycheck1, paycheck2 = excluded.paycheck2, "
                 "checking_start = excluded.checking_start",
                 (hh, _month(month), d["paycheck1"], d["paycheck2"], d["checking_start"]))
    conn.commit()
    return {"ok": True}


class Balance(BaseModel):
    id: int
    amount: int = Field(ge=-MONEY, le=MONEY)


class CheckinIn(BaseModel):
    paycheck1: Optional[int] = Field(default=None, ge=0, le=MONEY)
    paycheck2: Optional[int] = Field(default=None, ge=0, le=MONEY)
    checking: Optional[int] = Field(default=None, ge=-MONEY, le=MONEY)
    savings: list[Balance] = Field(default_factory=list, max_length=100)
    cards: list[Balance] = Field(default_factory=list, max_length=100)
    new_month: bool = False   # from the new-month card: also sets the month's paychecks


@app.post("/api/checkin/{month}")
def checkin(month: str, body: CheckinIn, request: Request, c=Depends(ctx)):
    """Every balance as the bank shows it, in one go. Checking becomes the month's starting
    number, savings are set, and each card gets a "Balance check" entry on the last day of
    the month before, so it owes exactly what was typed and new purchases add on top."""
    conn, hh = c
    month = _month(month)
    before = (date.fromisoformat(month + "-01") - timedelta(days=1)).isoformat()
    for b in body.savings + body.cards:
        _owned(conn, "accounts", b.id, hh)
    owed = {o["account_id"]: o["owed"] for o in state(request, month, c)["overview"]["cards"]}
    for b in body.cards:
        if b.id not in owed:
            raise HTTPException(422, "That isn't a credit card.")
    for b in body.savings:
        if b.amount < 0:
            raise HTTPException(422, "A savings balance can't be below zero.")
    with conn:
        if body.new_month:
            conn.execute("INSERT INTO months (household_id, month, paycheck1, paycheck2, checking_start) VALUES (?,?,?,?,?) "
                         "ON CONFLICT(household_id, month) DO UPDATE SET paycheck1 = excluded.paycheck1, "
                         "paycheck2 = excluded.paycheck2, checking_start = excluded.checking_start",
                         (hh, month, body.paycheck1, body.paycheck2, body.checking))
        else:   # any other time: checking becomes the month's start only if it doesn't have one yet
            conn.execute("INSERT INTO months (household_id, month, checking_start) VALUES (?,?,?) "
                         "ON CONFLICT(household_id, month) DO UPDATE SET checking_start = COALESCE(months.checking_start, excluded.checking_start)",
                         (hh, month, body.checking))
        if body.checking is not None and month == date.today().strftime("%Y-%m"):
            conn.execute("UPDATE settings SET checking_now = ?, checking_asof = ? WHERE household_id = ?",
                         (body.checking, date.today().isoformat(), hh))
        for b in body.savings:
            conn.execute("UPDATE accounts SET balance = ? WHERE id = ? AND household_id = ? AND kind IN ('emergency', 'hysa')",
                         (b.amount, b.id, hh))
        for b in body.cards:
            if b.amount != owed[b.id]:
                conn.execute("INSERT INTO payments (household_id, account_id, date, amount, note) VALUES (?,?,?,?,?)",
                             (hh, b.id, before, owed[b.id] - b.amount, "Balance check"))
    return {"ok": True}


# ---------- first-run guide ----------
class GuideIn(BaseModel):
    style: Literal["503020", "zero", "scratch"]
    pay: Cents
    bills: Cents = 0


class LimitIn(BaseModel):
    id: int
    monthly_limit: Cents


class StarterAccount(BaseModel):
    name: Name
    kind: Literal["credit", "checking", "cash", "emergency", "hysa"]
    balance: Cents = 0
    goal: Cents = 0
    credit_limit: Cents = 0
    owed: Cents = 0                                 # credit cards: what's on it now


class GuideSetupIn(BaseModel):
    accounts: list[StarterAccount] = Field(default_factory=list, max_length=30)
    categories: list[Name] = Field(default_factory=list, max_length=40)


class GuideDone(BaseModel):
    month: str
    pay: Optional[int] = Field(default=None, ge=0, le=MONEY)
    plan: Cents = 0
    limits: list[LimitIn] = Field(default_factory=list, max_length=200)


@app.post("/api/guide/suggest")
def guide_suggest(body: GuideIn, c=Depends(ctx)):
    conn, hh = c
    cats = _rows(conn, "SELECT id, name, counts FROM categories WHERE household_id = ? ORDER BY position, id", hh)
    plan, limits = plans.suggest(body.style, body.pay, body.bills, cats)
    return {"plan": plan, "categories": [{"id": c["id"], "name": c["name"], "monthly_limit": limits[c["id"]]}
                                         for c in cats if c["counts"]],
            "tight": body.style == "503020" and body.bills > body.pay // 2}


@app.post("/api/guide/setup")
def guide_setup(body: GuideSetupIn, c=Depends(ctx)):
    """The accounts and categories someone picked in the setup guide. Ones that already exist
    (same name) are left alone; categories from the starter list get their store rules."""
    conn, hh = c
    have_acct = {r[0].lower() for r in conn.execute("SELECT name FROM accounts WHERE household_id = ?", (hh,))}
    have_cat = {r[0].lower() for r in conn.execute("SELECT name FROM categories WHERE household_id = ?", (hh,))}
    pos = lambda t: conn.execute(f"SELECT COALESCE(MAX(position), -1) + 1 FROM {t} WHERE household_id = ?", (hh,)).fetchone()[0]
    with conn:
        for a in body.accounts:
            if a.name.lower() not in have_acct:
                aid = conn.execute("INSERT INTO accounts (household_id, name, kind, position, balance, goal, credit_limit) VALUES (?,?,?,?,?,?,?)",
                                   (hh, a.name, a.kind, pos("accounts"), a.balance, a.goal, a.credit_limit if a.kind == "credit" else 0)).lastrowid
                have_acct.add(a.name.lower())
                if a.kind == "credit" and a.owed:   # carried in from last month, like any other balance
                    conn.execute("INSERT INTO payments (household_id, account_id, date, amount, note) VALUES (?,?,?,?,?)",
                                 (hh, aid, (date.today().replace(day=1) - timedelta(days=1)).isoformat(), -a.owed, "Starting balance"))
        rules = {n: pats for n, _, _, pats in db.STARTER_CATEGORIES}
        for name in body.categories:
            if name.lower() in have_cat:
                continue
            cid = conn.execute("INSERT INTO categories (household_id, name, position) VALUES (?,?,?)", (hh, name, pos("categories"))).lastrowid
            have_cat.add(name.lower())
            for p in rules.get(name, []):
                conn.execute("INSERT INTO rules (household_id, category_id, pattern, position) VALUES (?,?,?,?)", (hh, cid, p, pos("rules")))
    return {"ok": True}


class SplitPart(BaseModel):
    amount: int = Field(ge=-MONEY, le=MONEY)
    category_id: Optional[int] = None


class SplitIn(BaseModel):
    parts: list[SplitPart] = Field(min_length=1, max_length=20)


@app.post("/api/transactions/{row_id}/split")
def split_purchase(row_id: int, body: SplitIn, c=Depends(ctx)):
    """Split one purchase across categories, or change or undo a split. The parts must add up
    to the purchase's total. Each part is its own row (same store, date and card), so budgets,
    reports and card balances need nothing special. One part puts it back together."""
    conn, hh = c
    _owned(conn, "transactions", row_id, hh)
    tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (row_id,)).fetchone()
    root = tx["split_id"] or tx["id"]
    group = conn.execute("SELECT id, amount FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?) ORDER BY id",
                         (hh, root, root)).fetchall()
    total = sum(r["amount"] for r in group)
    if sum(p.amount for p in body.parts) != total:
        raise HTTPException(422, f"The parts need to add up to {total / 100:,.2f}.")
    if any(p.amount == 0 for p in body.parts):
        raise HTTPException(422, "Each part needs an amount.")
    for p in body.parts:
        _owned(conn, "categories", p.category_id, hh)
    first = body.parts[0]
    keep = conn.execute("SELECT * FROM transactions WHERE id = ?", (root,)).fetchone()
    sid = root if len(body.parts) > 1 else None
    with conn:   # same total on the same card, so savings balances don't change
        conn.execute("DELETE FROM transactions WHERE household_id = ? AND split_id = ? AND id != ?", (hh, root, root))
        conn.execute("UPDATE transactions SET amount = ?, category_id = ?, split_id = ? WHERE id = ?", (first.amount, first.category_id, sid, root))
        for p in body.parts[1:]:
            conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, category_id, budget_month, split_id) "
                         "VALUES (?,?,?,?,?,?,?,?)", (hh, keep["account_id"], keep["date"], keep["description"], p.amount, p.category_id,
                                                     keep["budget_month"], root))
    return {"ok": True, "id": root}


@app.put("/api/paychecks")
def put_paycheck(body: PaycheckIn, c=Depends(ctx)):
    """Hours worked for one hourly payday. Saving again replaces them."""
    conn, hh = c
    _owned(conn, "incomes", body.income_id, hh)
    inc = dict(conn.execute("SELECT * FROM incomes WHERE id = ?", (body.income_id,)).fetchone())
    if not inc["hourly_rate"]:
        raise HTTPException(422, "Turn on paid by the hour for this pay first.")
    with conn:
        conn.execute("INSERT INTO paychecks (household_id, income_id, payday, shifts) VALUES (?,?,?,?) "
                     "ON CONFLICT(income_id, payday) DO UPDATE SET shifts = excluded.shifts",
                     (hh, body.income_id, body.payday, json.dumps(body.shifts)))
    return plan.hourly_estimate(inc, body.shifts)


@app.delete("/api/paychecks/{income_id}/{payday}")
def delete_paycheck(income_id: int, payday: str, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, "incomes", income_id, hh)
    with conn:
        conn.execute("DELETE FROM paychecks WHERE household_id = ? AND income_id = ? AND payday = ?", (hh, income_id, payday))
    return {"ok": True}


@app.post("/api/payday")
def payday_in(body: PayInIn, c=Depends(ctx)):
    """A paycheck came in. Logs it, learns the take-home share from hourly pay, and keeps the
    usual amount current: pay that changes follows the average of the last 3 real checks, and
    fixed pay changes only when you say so. The reply carries what's needed to undo all of it."""
    conn, hh = c
    _owned(conn, "incomes", body.income_id, hh)
    inc = dict(conn.execute("SELECT * FROM incomes WHERE id = ?", (body.income_id,)).fetchone())
    with conn:
        log_id = conn.execute("INSERT INTO income_log (household_id, date, amount, source) VALUES (?,?,?,?)",
                              (hh, body.payday, body.amount, inc["name"])).lastrowid
        _learn_keep(conn, hh, inc["name"], body.payday, body.amount)
        usual = inc["amount"]
        if inc["varies"] or inc["hourly_rate"]:
            last = [r[0] for r in conn.execute("SELECT amount FROM income_log WHERE household_id = ? AND source = ? "
                                               "ORDER BY date DESC, id DESC LIMIT 3", (hh, inc["name"]))]
            usual = round(sum(last) / len(last))
        elif body.make_usual:
            usual = body.amount
        if usual != inc["amount"]:
            conn.execute("UPDATE incomes SET amount = ? WHERE id = ?", (usual, inc["id"]))
    return {"log_id": log_id, "income_id": inc["id"], "prev_amount": inc["amount"], "prev_keep": inc["keep_pct"], "usual": usual}


@app.post("/api/payday/undo")
def payday_undo(body: PayUndoIn, c=Depends(ctx)):
    """Undo a logged paycheck: remove it and put back the usual amount and take-home share."""
    conn, hh = c
    _owned(conn, "income_log", body.log_id, hh)
    _owned(conn, "incomes", body.income_id, hh)
    with conn:
        conn.execute("DELETE FROM income_log WHERE id = ?", (body.log_id,))
        conn.execute("UPDATE incomes SET amount = ?, keep_pct = ? WHERE id = ?", (body.prev_amount, body.prev_keep, body.income_id))
    return {"ok": True}


def _learn_keep(conn, hh, source, day, net):
    """A real hourly paycheck came in: compare it with the estimate from its hours and remember
    the share kept after taxes, so the next estimate is closer."""
    row = conn.execute("SELECT i.*, p.shifts FROM incomes i JOIN paychecks p ON p.income_id = i.id "
                       "WHERE i.household_id = ? AND i.name = ? AND p.payday = ? AND i.hourly_rate > 0", (hh, source, day)).fetchone()
    if not row:
        return
    gross = plan.hourly_estimate(dict(row), json.loads(row["shifts"]))["gross"]
    if gross > 0:
        conn.execute("UPDATE incomes SET keep_pct = ? WHERE id = ?", (max(5000, min(10000, round(net * 10000 / gross))), row["id"]))


@app.get("/api/search")
def search(q: str = "", c=Depends(ctx)):
    """Purchases in every month that match the store, category, card or amount. Newest first."""
    conn, hh = c
    q = q.strip()[:60]
    if len(q) < 2:
        return {"results": [], "more": False}
    rules = [(r["pattern"], r["category_id"]) for r in
             conn.execute("SELECT pattern, category_id FROM rules WHERE household_id = ? ORDER BY position, id", (hh,))]
    cats = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM categories WHERE household_id = ?", (hh,))}
    try:
        cents = round(float(q.replace("$", "").replace(",", "")) * 100)
    except ValueError:
        cents = None
    rows = _rows(conn, "SELECT id, account_id, date, description, amount, category_id, budget_month, split_id "
                       "FROM transactions WHERE household_id = ?", hh)
    low = q.lower()
    out = []
    for r in rows:
        r["auto_category_id"] = rules_mod.categorize(r["description"], r["category_id"], rules)
        cat = cats.get(r["auto_category_id"]) or ""
        if (low in r["description"].lower() or low in cat.lower() or (cents is not None and abs(r["amount"]) == cents)):
            out.append(r)
    # a match on one part of a split brings the whole purchase along
    roots = {r["split_id"] for r in out if r["split_id"]}
    have = {r["id"] for r in out}
    for r in rows:
        if r["id"] not in have and (r["split_id"] in roots or r["id"] in roots):
            r.setdefault("auto_category_id", rules_mod.categorize(r["description"], r["category_id"], rules))
            out.append(r); have.add(r["id"])
    out.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    return {"results": out[:500], "more": len(out) > 500}


GUIDE_STEPS = ("pay", "accounts", "savings", "spending", "bills", "subs", "tools", "style", "limits", "done")


class GuideStepIn(BaseModel):
    step: Literal[GUIDE_STEPS]


@app.put("/api/guide/step")
def guide_step(body: GuideStepIn, c=Depends(ctx)):
    """Remember where the first-run guide is, so closing the app picks up there."""
    conn, hh = c
    conn.execute("UPDATE settings SET guide_step = ? WHERE household_id = ?", (body.step, hh))
    conn.commit()
    return {"ok": True}


# ---------- invite links: join this household, or start your own ----------


class InviteIn(BaseModel):
    where: Literal["mine", "new"]
    role: Literal[ROLES] = "editor"
    days: Literal[1, 3, 7, 30] = 7   # how long the link works


@app.post("/api/admin/invites", status_code=201)
def make_invite(body: InviteIn, request: Request, c=Depends(admin_ctx)):
    """A one-time link, good for 1 to 30 days. Only a hash is kept, so the link is shown once."""
    _password_mode()
    conn, hh = c
    token = secrets.token_urlsafe(24)
    role = body.role if body.where == "mine" else "admin"   # someone starting their own budget runs it
    cur = conn.execute("INSERT INTO invites (token_hash, household_id, role, created_by, expires_at) VALUES (?,?,?,?,?)",
                       (hashlib.sha256(token.encode()).hexdigest(), hh if body.where == "mine" else None, role,
                        request.state.user["id"], int(time.time()) + body.days * 24 * 3600))
    conn.commit()
    return {"id": cur.lastrowid, "token": token, "expires_at": int(time.time()) + body.days * 24 * 3600}


# ---------- the app's address: used in invite and reset links ----------
APP_URL_RE = re.compile(r"https?://[A-Za-z0-9.:\[\]-]{1,200}(/[A-Za-z0-9._~/-]*)?")


class AppUrlIn(BaseModel):
    url: str = Field(max_length=200)


@app.get("/api/admin/app-url")
def get_app_url(c=Depends(admin_ctx)):
    return {"url": mail.app_url(), "from_env": bool(os.environ.get("APP_URL", "").strip())}


@app.put("/api/admin/app-url")
def set_app_url(body: AppUrlIn, c=Depends(admin_ctx)):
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


@app.get("/api/admin/invites")
def list_invites(c=Depends(admin_ctx)):
    conn, _ = c
    rows = _rows(conn, "SELECT i.id, i.role, i.expires_at, i.household_id, h.name AS household FROM invites i "
                       "LEFT JOIN households h ON h.id = i.household_id WHERE i.used_by IS NULL AND i.expires_at > ? ORDER BY i.id DESC", int(time.time()))
    return {"invites": rows}


@app.delete("/api/admin/invites/{invite_id}")
def cancel_invite(invite_id: int, c=Depends(admin_ctx)):
    conn, _ = c
    conn.execute("DELETE FROM invites WHERE id = ? AND used_by IS NULL", (invite_id,))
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


@app.get("/api/invite")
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


@app.post("/api/invite/accept")
def accept_invite(body: JoinIn, request: Request, response: Response):
    """Make an account from an invite link and sign in. They choose their own password."""
    _password_mode()
    conn = db.connect()
    try:
        row = _invite(conn, body.token, request)
        username = body.username.strip().lower()
        auth.check_username(username)
        auth.check_new_password(body.password)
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
                hh = db.create_household(conn, db.unused_household_name(conn, body.household or (body.name.strip() + "'s budget" if body.name.strip() else "My budget")))
            uid = db.add_user_to(conn, username, hh, auth.hash_password(body.password), is_admin=row["role"] == "admin", can_edit=row["role"] != "viewer")
        except db.IntegrityError:   # the same username taken a moment ago: give the link back
            conn.rollback()
            conn.execute("UPDATE invites SET expires_at = ? WHERE id = ?", (row["expires_at"], row["id"]))
            conn.commit()
            raise HTTPException(409, "That username is taken. Try another.")
        if body.name.strip():
            conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps({**DEFAULT_PREFS, "name": " ".join(body.name.split())}), uid))
        conn.execute("UPDATE invites SET used_by = ? WHERE id = ?", (uid, row["id"]))
        conn.commit()
        auth.record(conn, username, uid, auth.client_ip(request), request.headers.get("user-agent", ""), 1)
        auth.set_cookie(response, request, auth.create_session(conn, uid))
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/guide/done")
def guide_done(body: GuideDone, c=Depends(ctx)):
    conn, hh = c
    month = _month(body.month)
    for lim in body.limits:
        _owned(conn, "categories", lim.id, hh)
    with conn:
        for lim in body.limits:
            conn.execute("UPDATE categories SET monthly_limit = ? WHERE id = ? AND household_id = ?",
                         (lim.monthly_limit, lim.id, hh))
        if body.pay:
            first = body.pay // 2  # most people are paid twice a month; Setup can change it
            conn.execute("INSERT INTO months (household_id, month, paycheck1, paycheck2) VALUES (?,?,?,?) "
                         "ON CONFLICT(household_id, month) DO UPDATE SET paycheck1 = excluded.paycheck1, "
                         "paycheck2 = excluded.paycheck2", (hh, month, first, body.pay - first))
        conn.execute("UPDATE settings SET plan = ?, onboarded = 1 WHERE household_id = ?", (body.plan, hh))
    return {"ok": True}


@app.post("/api/guide/skip")
def guide_skip(c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET onboarded = 1 WHERE household_id = ?", (hh,))
    conn.commit()
    return {"ok": True}


@app.post("/api/import")
def import_csv(body: ImportIn, c=Depends(ctx)):
    conn, hh = c
    acct = conn.execute("SELECT csv_negative_is_spend FROM accounts WHERE id = ? AND household_id = ?",
                        (body.account_id, hh)).fetchone()
    if not acct:
        raise HTTPException(404, "No such account.")
    try:
        rows, errors = importer.parse(body.csv, bool(acct["csv_negative_is_spend"]))
    except importer.CsvError as e:
        raise HTTPException(422, str(e))
    added, skipped = importer.store(conn, hh, body.account_id, rows)
    months = sorted({r["date"][:7] for r in rows})
    return {"added": added, "skipped": skipped, "errors": errors[:20], "error_count": len(errors),
            "months": months}


# Generic routes last, so /api/import and /api/months/... match first.
class PaidIn(BaseModel):
    month: str
    paid: Optional[bool] = None   # None goes back to "paid once the due date passes"


@app.put("/api/bills/{bill_id}/paid")
def mark_paid(bill_id: int, body: PaidIn, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, "bills", bill_id, hh)
    month = _month(body.month)
    with conn:
        if body.paid is None:
            conn.execute("DELETE FROM bill_marks WHERE bill_id = ? AND month = ?", (bill_id, month))
        else:
            conn.execute("INSERT INTO bill_marks (household_id, bill_id, month, paid) VALUES (?,?,?,?) "
                         "ON CONFLICT(bill_id, month) DO UPDATE SET paid = excluded.paid", (hh, bill_id, month, int(body.paid)))
    return {"ok": True}


class OrderIn(BaseModel):
    ids: list[int] = Field(max_length=500)


@app.put("/api/order/{kind}")
def reorder(kind: Literal["accounts", "categories", "bills"], body: OrderIn, c=Depends(ctx)):
    """Save a new order from drag and drop. The list holds the rows shown (each once, all yours);
    rows not in it, like savings accounts kept on their own card, keep their order after them."""
    conn, hh = c
    have = [r[0] for r in conn.execute(f"SELECT id FROM {kind} WHERE household_id = ? ORDER BY position, id", (hh,))]
    if len(body.ids) != len(set(body.ids)) or not set(body.ids) <= set(have):
        raise HTTPException(422, "The list doesn't match. Reload the page and try again.")
    order = list(body.ids) + [i for i in have if i not in set(body.ids)]
    with conn:
        for pos, row_id in enumerate(order):
            conn.execute(f"UPDATE {kind} SET position = ? WHERE id = ? AND household_id = ?", (pos, row_id, hh))
    return {"ok": True}


@app.post("/api/{kind}", status_code=201)
def create(kind: Kind, body: dict = Body(...), c=Depends(ctx)):
    conn, hh = c
    data = _validate(kind, body, conn, hh)
    if RESOURCES[kind][2]:
        data["position"] = conn.execute(f"SELECT COALESCE(MAX(position), -1) + 1 FROM {kind} "
                                        "WHERE household_id = ?", (hh,)).fetchone()[0]
    cols = ["household_id"] + list(data)
    cur = conn.execute(f"INSERT INTO {kind} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       [hh] + list(data.values()))
    if kind == "transactions":
        db.savings_effect(conn, hh, data["account_id"], data["amount"])
    if kind == "payments" and data.get("from_id"):
        db.savings_effect(conn, hh, data["from_id"], data["amount"])
    if kind == "income_log":
        _learn_keep(conn, hh, data["source"], data["date"], data["amount"])
    conn.commit()
    return {"id": cur.lastrowid}


@app.put("/api/{kind}/{row_id}")
def update(kind: Kind, row_id: int, body: dict = Body(...), c=Depends(ctx)):
    conn, hh = c
    _owned(conn, kind, row_id, hh)
    data = _validate(kind, body, conn, hh)
    if kind == "transactions":   # put the old amount back, then take the new one
        old = conn.execute("SELECT account_id, amount FROM transactions WHERE id = ?", (row_id,)).fetchone()
        db.savings_effect(conn, hh, old["account_id"], old["amount"], -1)
        db.savings_effect(conn, hh, data["account_id"], data["amount"])
    if kind == "payments":
        old = conn.execute("SELECT from_id, amount FROM payments WHERE id = ?", (row_id,)).fetchone()
        if old["from_id"]:
            db.savings_effect(conn, hh, old["from_id"], old["amount"], -1)
        if data.get("from_id"):
            db.savings_effect(conn, hh, data["from_id"], data["amount"])
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE {kind} SET {sets} WHERE id = ? AND household_id = ?", list(data.values()) + [row_id, hh])
    conn.commit()
    return {"ok": True}


@app.delete("/api/{kind}/{row_id}")
def delete(kind: Kind, row_id: int, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, kind, row_id, hh)
    if kind == "transactions":
        old = conn.execute("SELECT account_id, amount FROM transactions WHERE id = ?", (row_id,)).fetchone()
        db.savings_effect(conn, hh, old["account_id"], old["amount"], -1)
    if kind == "payments":   # money paid from savings goes back into it
        old = conn.execute("SELECT from_id, amount FROM payments WHERE id = ?", (row_id,)).fetchone()
        if old["from_id"]:
            db.savings_effect(conn, hh, old["from_id"], old["amount"], -1)
    try:
        conn.execute(f"DELETE FROM {kind} WHERE id = ? AND household_id = ?", (row_id, hh))
        conn.commit()
    except db.IntegrityError:
        raise HTTPException(409, "It still has purchases or bills. Move or remove those first.")
    return {"ok": True}
