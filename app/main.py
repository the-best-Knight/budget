import os
import re
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Optional
from urllib.parse import urlparse

from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError, field_validator

from . import auth, budget, db, importer

STATIC = Path(__file__).parent / "static"
BACKUP_DIR = os.environ.get("BACKUP_DIR", "data/backups")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_BODY = 6 * 1024 * 1024
MONEY = 1_000_000_000  # $10M in cents, a sanity cap on every amount

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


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
    conn = db.init()
    if auth.DEV_USER and db.household_for(conn, auth.DEV_USER) is None:
        db.add_user(conn, auth.DEV_USER, "Home")
    conn.close()
    if BACKUP_DIR:
        threading.Thread(target=_backup_loop, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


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
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


def ctx(request: Request):
    email = auth.current_email(request)
    conn = db.connect()
    try:
        hh = db.household_for(conn, email)
        if hh is None:
            raise HTTPException(403, f"{email} isn't set up yet. Ask the admin to run add-user.")
        request.state.email = email
        yield conn, hh
    finally:
        conn.close()


# ---------- models (amounts are cents) ----------
Name = Annotated[str, Field(min_length=1, max_length=60)]
Cents = Annotated[int, Field(ge=0, le=MONEY)]


class AccountIn(BaseModel):
    name: Name
    kind: Literal["credit", "checking", "cash"]
    csv_negative_is_spend: bool = True


class CategoryIn(BaseModel):
    name: Name
    monthly_limit: Cents
    counts: bool = True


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

    @field_validator("date")
    @classmethod
    def iso(cls, v):
        date.fromisoformat(v)
        return v


class SettingsIn(BaseModel):
    emergency: Cents
    savings: Cents
    goal_emergency: Cents
    goal_savings: Cents
    plan: Cents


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
    "bills": (BillIn, {"account_id": "accounts"}, False),
    "transactions": (TransactionIn, {"account_id": "accounts", "category_id": "categories"}, False),
}
Kind = Literal["accounts", "categories", "rules", "bills", "transactions"]


def _rows(conn, sql, *args):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _owned(conn, table, row_id, hh):
    if row_id is None:
        return
    if not conn.execute(f"SELECT 1 FROM {table} WHERE id = ? AND household_id = ?", (row_id, hh)).fetchone():
        raise HTTPException(404, f"No such {table[:-1]}.")


def _validate(kind, body, conn, hh):
    model, refs, _ = RESOURCES[kind]
    try:
        data = model.model_validate(body).model_dump()
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False))
    for field, table in refs.items():
        _owned(conn, table, data.get(field), hh)
    return data


def _month(month):
    if not MONTH_RE.match(month or ""):
        raise HTTPException(422, "month must look like 2026-11")
    return month


# ---------- routes ----------
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/api/state")
def state(request: Request, month: Optional[str] = None, c=Depends(ctx)):
    conn, hh = c
    month = _month(month or date.today().strftime("%Y-%m"))
    accounts = _rows(conn, "SELECT * FROM accounts WHERE household_id = ? ORDER BY position, id", hh)
    categories = _rows(conn, "SELECT * FROM categories WHERE household_id = ? ORDER BY position, id", hh)
    rules = _rows(conn, "SELECT * FROM rules WHERE household_id = ? ORDER BY position, id", hh)
    bills = _rows(conn, "SELECT * FROM bills WHERE household_id = ? ORDER BY due_day, id", hh)
    txs = _rows(conn, "SELECT id, account_id, date, description, amount, category_id FROM transactions "
                      "WHERE household_id = ? AND date LIKE ? ORDER BY date, id", hh, month + "-%")
    settings = dict(conn.execute("SELECT * FROM settings WHERE household_id = ?", (hh,)).fetchone())
    mrow = conn.execute("SELECT paycheck1, paycheck2, checking_start FROM months "
                        "WHERE household_id = ? AND month = ?", (hh, month)).fetchone()
    mrow = dict(mrow) if mrow else {"paycheck1": None, "paycheck2": None, "checking_start": None}
    overview = budget.compute(month, date.today(), categories, rules, accounts, txs, bills, mrow, settings)
    for tx in txs:
        tx["auto_category_id"] = overview["tx_category"][tx["id"]]
    del overview["tx_category"]
    for r in (accounts, categories, rules, bills):
        for x in r:
            x.pop("household_id", None)
    settings.pop("household_id")
    return {"email": request.state.email, "month": month, "today": date.today().isoformat(), "accounts": accounts, "categories": categories,
            "rules": rules, "bills": bills, "transactions": txs, "settings": settings, "month_values": mrow,
            "overview": overview}


@app.put("/api/settings")
def put_settings(body: SettingsIn, c=Depends(ctx)):
    conn, hh = c
    d = body.model_dump()
    conn.execute(f"UPDATE settings SET {', '.join(f'{k} = ?' for k in d)} WHERE household_id = ?",
                 list(d.values()) + [hh])
    conn.commit()
    return {"ok": True}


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
    conn.commit()
    return {"id": cur.lastrowid}


@app.put("/api/{kind}/{row_id}")
def update(kind: Kind, row_id: int, body: dict = Body(...), c=Depends(ctx)):
    conn, hh = c
    _owned(conn, kind, row_id, hh)
    data = _validate(kind, body, conn, hh)
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE {kind} SET {sets} WHERE id = ? AND household_id = ?", list(data.values()) + [row_id, hh])
    conn.commit()
    return {"ok": True}


@app.delete("/api/{kind}/{row_id}")
def delete(kind: Kind, row_id: int, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, kind, row_id, hh)
    try:
        conn.execute(f"DELETE FROM {kind} WHERE id = ? AND household_id = ?", (row_id, hh))
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "It still has purchases or bills. Move or remove those first.")
    return {"ok": True}
