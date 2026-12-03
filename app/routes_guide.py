"""The first-run guide."""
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
from fastapi import APIRouter

from .core import *  # noqa: F401,F403

router = APIRouter()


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
    kind_label: Optional[str] = Field(default=None, max_length=40)


class GuideSetupIn(BaseModel):
    accounts: list[StarterAccount] = Field(default_factory=list, max_length=30)
    categories: list[Name] = Field(default_factory=list, max_length=40)


class GuideDone(BaseModel):
    month: str
    pay: Optional[int] = Field(default=None, ge=0, le=MONEY)
    plan: Cents = 0
    limits: list[LimitIn] = Field(default_factory=list, max_length=200)


@router.post("/api/guide/suggest")
def guide_suggest(body: GuideIn, c=Depends(ctx)):
    conn, hh = c
    cats = _rows(conn, "SELECT id, name, counts FROM categories WHERE household_id = ? ORDER BY position, id", hh)
    plan, limits = plans.suggest(body.style, body.pay, body.bills, cats)
    return {"plan": plan, "categories": [{"id": c["id"], "name": c["name"], "monthly_limit": limits[c["id"]]}
                                         for c in cats if c["counts"]],
            "tight": body.style == "503020" and body.bills > body.pay // 2}


@router.post("/api/guide/setup")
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
                aid = conn.execute("INSERT INTO accounts (household_id, name, kind, position, balance, goal, credit_limit, kind_label, balance_from) VALUES (?,?,?,?,?,?,?,?,?)",
                                   (hh, a.name, a.kind, pos("accounts"), a.balance, a.goal, a.credit_limit if a.kind == "credit" else 0,
                                    (a.kind_label or "").strip() or None if a.kind in ("emergency", "hysa") else None,
                                    date.today().isoformat() if a.kind == "credit" else None)).lastrowid
                have_acct.add(a.name.lower())
                # what it owes today carries in from last month; purchases dated before today are
                # history (they count in spending, not in this balance)
                if a.kind == "credit" and a.owed:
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




GUIDE_STEPS = ("pay", "accounts", "savings", "spending", "bills", "subs", "tools", "style", "limits", "done")


class GuideStepIn(BaseModel):
    step: Literal[GUIDE_STEPS]


@router.put("/api/guide/step")
def guide_step(body: GuideStepIn, c=Depends(ctx)):
    """Remember where the first-run guide is, so closing the app picks up there."""
    conn, hh = c
    conn.execute("UPDATE settings SET guide_step = ? WHERE household_id = ?", (body.step, hh))
    conn.commit()
    return {"ok": True}




@router.post("/api/guide/done")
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


@router.post("/api/guide/later")
def guide_later(c=Depends(ctx)):
    """Finish later: the guide stops opening on its own (onboarded 2) but keeps its place, and
    Setup offers to pick up where it left off."""
    conn, hh = c
    conn.execute("UPDATE settings SET onboarded = 2 WHERE household_id = ? AND onboarded = 0", (hh,))
    conn.commit()
    return {"ok": True}


@router.post("/api/guide/skip")
def guide_skip(c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET onboarded = 1 WHERE household_id = ?", (hh,))
    conn.commit()
    return {"ok": True}
