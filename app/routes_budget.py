"""The month: its numbers, reports, card balances, starting numbers, the balance check-in and the export."""
import calendar
import json
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import auth, db, subs
from .core import BM, _month, _owned, _prefs, _rows, ctx, loading_ctx
from .domain import budget, debts_goals, plan
from .models.budgeting import BudgetPrefsIn, MonthIn, SettingsIn
from .models.common import MONEY
from .models.planning import PlanPrefsIn, RetirePrefsIn
from .routes_money import trips
from .services import subscriptions as subscriptions_service

router = APIRouter()


@router.get("/api/state")
def state(request: Request, month: Optional[str] = None, c=Depends(ctx)):
    conn, hh = c
    month = _month(month or date.today().strftime("%Y-%m"))
    accounts = _rows(conn, "SELECT * FROM accounts WHERE household_id = ? ORDER BY position, id", hh)
    categories = _rows(conn, "SELECT * FROM categories WHERE household_id = ? ORDER BY position, id", hh)
    rules = _rows(conn, "SELECT * FROM rules WHERE household_id = ? ORDER BY position, id", hh)
    bills = _rows(conn, "SELECT * FROM bills WHERE household_id = ? ORDER BY position, id", hh)
    today = date.today()
    sub_list = _rows(conn, "SELECT * FROM subscriptions WHERE household_id = ? ORDER BY position, id", hh)
    for sb in sub_list:
        nxt = subs.next_charge(sb, today) if sb["active"] else None
        sb["next_date"] = nxt.isoformat() if nxt else None
        # charges earlier this month, for Coming up's Earlier this month
        sb["charged"] = [d.isoformat() for d in subs.charges_in(sb, today.strftime("%Y-%m")) if d < today] if sb["active"] else []
        sb["month_dates"] = [d.isoformat() for d in subs.charges_in(sb, month)] if sb["active"] else []   # for the calendar
        sb["per_month"] = subs.per_month(sb)
        sb.pop("household_id")
    txs = _rows(conn, "SELECT id, account_id, date, description, amount, category_id, budget_month, split_id, added_by, trip_id FROM transactions "
                      f"WHERE household_id = ? AND {BM} = ? ORDER BY date, id", hh, month)
    # Store names typed in the last 120 days, most used first, for the add form's suggestions.
    stores = [r[0] for r in conn.execute(
        "SELECT description FROM transactions WHERE household_id = ? AND date >= date('now', 'localtime', '-120 days') "
        "GROUP BY description ORDER BY COUNT(*) DESC, MAX(date) DESC LIMIT 200", (hh,))]
    settings = dict(conn.execute("SELECT * FROM settings WHERE household_id = ?", (hh,)).fetchone())
    mrow = conn.execute("SELECT paycheck1, paycheck2, checking_start, checking_from FROM months "
                        "WHERE household_id = ? AND month = ?", (hh, month)).fetchone()
    carry = None if mrow else _carry(conn, hh, month, categories, rules, accounts, bills, settings)
    mrow = dict(mrow) if mrow else {"paycheck1": None, "paycheck2": None, "checking_start": None}
    # Rollover: categories that carry money between months get last month's leftover (or
    # overspending) added to this month's limit. The editable limits stay as they are.
    roll = _rollover(conn, hh, month, categories, rules, accounts, bills, settings)
    effective = [dict(c, monthly_limit=c["monthly_limit"] + roll.get(c["id"], 0)) for c in categories]
    received = _rows(conn, "SELECT id, date, amount, source, COALESCE(payday, date) AS payday FROM income_log "
                           "WHERE household_id = ? AND date LIKE ? ORDER BY date, id", hh, month + "-%")   # money: the day it came in
    logged = _rows(conn, "SELECT id, date, amount, source, COALESCE(payday, date) AS payday FROM income_log "
                         "WHERE household_id = ? AND COALESCE(payday, date) LIKE ? ORDER BY payday, id", hh, month + "-%")   # which paydays are done
    cf = mrow.get("checking_from")   # pay logged for days before checking was typed in is already in it
    # Pay from before then still paid this month's bills: count it as the month's pay, logged or expected.
    # Paydays not logged yet still count toward the month's pay, at their usual amount (or the
    # hours estimate), so one paycheck in doesn't make the month look short.
    before = coming = 0
    got = {(r["source"], r["payday"]): r["amount"] for r in logged}
    hours = {(r[0], r[1]): r[2] for r in conn.execute("SELECT income_id, payday, shifts FROM paychecks WHERE household_id = ?", (hh,))}
    for inc in _rows(conn, "SELECT * FROM incomes WHERE household_id = ?", hh):
        for d in plan.paydays(inc, month):
            day, sh = d.isoformat(), hours.get((inc["id"], d.isoformat()))
            usual = plan.hourly_estimate(inc, json.loads(sh))["net"] if sh and inc["hourly_rate"] else inc["amount"]
            if cf and day < cf:
                before += got.get((inc["name"], day), usual)
            elif (inc["name"], day) not in got:
                coming += usual
    overview = budget.compute(month, date.today(), effective, rules, accounts, txs, bills, mrow, settings,
                              _marks(conn, hh, month), extra_income=sum(r["amount"] for r in received if not cf or r["date"] >= cf),
                              earlier_income=before, coming_income=coming, moved=_moved(conn, hh, cf or month + "-01", month + "-31"))
    overview["received"] = received
    overview["logged"] = logged
    overview["rollover"] = {str(k): v for k, v in roll.items()}
    overview["cards"] = _cards(conn, hh, month, accounts, bills, overview)
    for tx in txs:
        tx["auto_category_id"] = overview["tx_category"][tx["id"]]
    del overview["tx_category"]
    for r in (accounts, categories, rules, bills):
        for x in r:
            x.pop("household_id", None)
    settings.pop("household_id")
    # Who's who, so a purchase can say who added it. Only when more than one person shares the budget.
    folks = conn.execute("SELECT id, username, prefs FROM users WHERE household_id = ?", (hh,)).fetchall()
    people = {str(u["id"]): {"name": _prefs(u)["name"] or u["username"], "icon": _prefs(u)["icon"]} for u in folks} if len(folks) > 1 else {}
    return {"people": people, "user": request.state.user["username"], "month": month, "today": date.today().isoformat(), "accounts": accounts, "categories": categories,
            "rules": rules, "bills": bills, "stores": stores, "transactions": txs, "settings": settings, "month_values": mrow,
            "overview": overview, "carry": carry, "subscriptions": sub_list,
            "found": subscriptions_service.found(conn, hh, today), **_plan(conn, hh, month, accounts, bills, sub_list, settings, overview)}


def _plan(conn, hh, month, accounts, bills, sub_list, settings, overview):
    """Income, goals, debts, assets, the checking forecast, safe to spend and net worth history."""
    lists = {k: _rows(conn, f"SELECT * FROM {k} WHERE household_id = ? ORDER BY position, id", hh)
             for k in ("incomes", "goals", "debts", "assets", "retirement", "pay_parts")}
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
        # what's left checking since that day: purchases (not transfers) and card payments
        since = asof.isoformat(), today.isoformat()
        # on the day it was typed, only what was saved after: the rest was already in the number
        tx_mark, pay_mark = settings.get("checking_tx") or 0, settings.get("checking_pay") or 0
        out = conn.execute("SELECT COALESCE(SUM(t.amount), 0) FROM transactions t JOIN accounts a ON a.id = t.account_id "
                           "LEFT JOIN categories c ON c.id = t.category_id WHERE t.household_id = ? AND a.kind = 'checking' "
                           "AND t.date BETWEEN ? AND ? AND (t.date > ? OR t.id > ?) AND COALESCE(c.counts, 1)", (hh, *since, since[0], tx_mark)).fetchone()[0]
        out += conn.execute("SELECT COALESCE(SUM(p.amount), 0) FROM payments p LEFT JOIN accounts a ON a.id = p.from_id "
                            "JOIN accounts t ON t.id = p.account_id "   # moves to savings: _moved, below
                            "WHERE p.household_id = ? AND (p.from_id IS NULL OR a.kind = 'checking') AND t.kind NOT IN ('emergency', 'hysa') AND p.date BETWEEN ? AND ? "
                            "AND (p.date > ? OR p.id > ?) AND p.amount > 0 AND COALESCE(p.note, '') NOT IN ('Balance check', 'Starting balance')",
                            (hh, *since, since[0], pay_mark)).fetchone()[0]
        out += _moved(conn, hh, *since, after=pay_mark)
        # and what came in or went out on its own since: pay that was logged, checking bills whose
        # due date passed (or marked paid) and subscriptions. From there the forecast runs from today.
        logged_pay = _rows(conn, "SELECT source, date, amount, COALESCE(payday, date) AS payday FROM income_log WHERE household_id = ? AND date BETWEEN ? AND ?", hh, *since)
        out -= sum(p["amount"] for p in logged_pay if p["date"] > asof.isoformat())   # pay from the day it was typed is in it
        skip = {(p["source"], p["payday"]) for p in logged_pay}
        months = {}
        for mo in plan._months_from(asof, today):
            months[mo] = _marks(conn, hh, mo)
        for b in bills:
            if kinds.get(b["account_id"]) != "checking":
                continue
            for mo, marks in months.items():
                y, m = map(int, mo.split("-"))
                due = date(y, m, min(b["due_day"], calendar.monthrange(y, m)[1]))
                paid = marks[b["id"]] if b["id"] in marks else due < today
                if paid and (asof < due or (mo == today.strftime("%Y-%m") and due >= today)):
                    out += b["amount"]   # came out since (or was paid early: not coming again)
                if paid or due < today:
                    skip.add((b["name"], due.isoformat()))
        for sub in sub_list:
            if sub["active"] and kinds.get(sub["account_id"]) == "checking":
                for mo in months:
                    for d in plan.charges_in(sub, mo):
                        if asof < d < today:
                            out += sub["amount"]
        now = settings["checking_now"] - out
        fc = plan.forecast(now, today, lists["incomes"], bills, sub_list, kinds, days=30,
                           amounts={k: v["net"] for k, v in estimates.items()}, skip=skip, with_start=asof < today)   # typed today: today's are in it
        fc["as_of"], fc["spent_since"], fc["now"] = asof.isoformat(), out, now
    # Safe to spend until the next payday: this month only, and only once checking has been typed in.
    # Checking pays this month's card spending that counts (as in the month's checking estimate), up
    # to what the card still owes: purchases that don't count, like ones savings covers, are left out.
    # It's never more than the budget has left for those days, so it can't disagree with Left to spend.
    safe = None
    if fc and month == today.strftime("%Y-%m"):
        spent_on = {o["account_id"]: o["amount"] for o in overview.get("owed", [])}
        cards = [{"name": c["name"], "amount": min(max(0, c["owed"]), spent_on.get(c["account_id"], 0))} for c in overview.get("cards", [])]
        # Buckets kept in checking are left alone. What went into them this month is part of the savings
        # plan already done, the same as a move to a savings account, so it isn't taken off twice.
        kept = [g for g in lists["goals"] if kinds.get(g["account_id"]) == "checking"]
        put_in = conn.execute("SELECT COALESCE(SUM(l.amount), 0) FROM goal_log l JOIN goals g ON g.id = l.goal_id JOIN accounts a ON a.id = g.account_id "
                              "WHERE l.household_id = ? AND a.kind = 'checking' AND substr(l.date, 1, 7) = ?", (hh, month)).fetchone()[0]
        save_left = max(0, (settings.get("plan") or 0) - _moved(conn, hh, month + "-01", month + "-31") - max(0, put_in))
        safe = plan.safe_to_spend(fc, today, save_left, cards, overview["left"], [{"name": g["name"], "amount": g["saved"]} for g in kept])
    # net worth: savings, checking and other things owned, minus debts and what's on the cards
    owned = (sum(a["balance"] for a in accounts if a["kind"] in db.SAVINGS_KINDS) + (fc["now"] if fc else 0)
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
    if settings.get("checking_asof"):   # pay from before checking was typed in is already in that balance
        first = max(first, date.fromisoformat(settings["checking_asof"]))
    logged = {(r[0], r[1]) for r in conn.execute("SELECT source, COALESCE(payday, date) FROM income_log WHERE household_id = ? AND COALESCE(payday, date) >= ?", (hh, first.isoformat()))}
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
    # paydays from today through the next 30 days, across months, not logged yet: Coming up
    soon_end = today + timedelta(days=30)
    got_soon = {(r[0], r[1]) for r in conn.execute("SELECT source, COALESCE(payday, date) FROM income_log WHERE household_id = ? AND COALESCE(payday, date) >= ?", (hh, today.isoformat()))}
    soon = []
    for i in lists["incomes"]:
        for mo in sorted({today.strftime("%Y-%m"), soon_end.strftime("%Y-%m")}):
            for d in plan.paydays(i, mo):
                if today <= d <= soon_end and (i["name"], d.isoformat()) not in got_soon:
                    est = estimates.get((i["id"], d.isoformat()))
                    soon.append({"name": i["name"], "income_id": i["id"], "date": d.isoformat(), "amount": est["net"] if est else i["amount"]})
    return {**lists, "trips": trips(conn, hh), "forecast": fc, "safe": safe, "pay_soon": sorted(soon, key=lambda p: p["date"]), "networth": {"assets": owned, "debts": owed, "history": history},
            "retire": plan.retirement(lists["retirement"], settings),
            "goal_needs": {g["id"]: debts_goals.goal_need(g, today) for g in lists["goals"]}, "goals_need": debts_goals.goals_need(lists["goals"], today),
            "payoff": {o: debts_goals.payoff(lists["debts"], settings.get("debt_extra") or 0, o) for o in ("snowball", "avalanche")},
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
                          _marks(conn, hh, prev), moved=_moved(conn, hh, prev + "-01", prev + "-31"))
    return {"from": prev, "paycheck1": prow["paycheck1"], "paycheck2": prow["paycheck2"],
            "checking_start": last["checking_after"]}


def _moved(conn, hh, start, end, after=0):
    """Money moved from checking into savings between two days, less what came back the other way.
    after: on the first day, only payments newer than this id (older ones were in a balance typed that day)."""
    return conn.execute(
        "SELECT COALESCE(SUM(CASE WHEN t.kind = 'checking' THEN -p.amount ELSE p.amount END), 0) FROM payments p "
        "JOIN accounts t ON t.id = p.account_id LEFT JOIN accounts f ON f.id = p.from_id "
        "WHERE p.household_id = ? AND p.date BETWEEN ? AND ? AND (p.date > ? OR p.id > ?) AND t.kind IN ('checking', 'emergency', 'hysa') "
        "AND (t.kind = 'checking') = COALESCE(f.kind IN ('emergency', 'hysa'), 0)", (hh, start, end, start, after)).fetchone()[0]


def _mark_checking(conn, hh):
    """Checking was just typed in: what's already saved for today is in that number."""
    conn.execute("UPDATE settings SET checking_tx = (SELECT COALESCE(MAX(id), 0) FROM transactions WHERE household_id = ?), "
                 "checking_pay = (SELECT COALESCE(MAX(id), 0) FROM payments WHERE household_id = ?) WHERE household_id = ?", (hh, hh, hh))


@router.post("/api/months/{month}/subscription-charges")
def post_subscription_charges(month: str, c=Depends(loading_ctx)):
    """The page asks for this before it loads a month: that month's subscription charges up to today
    become purchases, once. Loading the month itself (GET /api/state) saves nothing."""
    conn, hh = c
    return {"added": subscriptions_service.post_due_charges(conn, hh, _month(month), date.today())}


@router.put("/api/settings")
def put_settings(body: SettingsIn, c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET plan = ? WHERE household_id = ?", (body.plan, hh))   # savings balances live on accounts now
    conn.commit()
    return {"ok": True}


@router.get("/api/reports")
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
    for m, amt in conn.execute("SELECT substr(date, 1, 7), SUM(amount) FROM income_log WHERE household_id = ? AND date >= ? AND date < ? "
                               "GROUP BY 1", (hh, months[0] + "-01", _next_month(end) + "-01")):
        pay[m] = pay.get(m, 0) + amt   # pay logged on its payday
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


def over_limit(conn, hh, month):
    """How far over its limit each category is this month, carried-over money included. For phone alerts."""
    accounts, categories, rules, bills = (_rows(conn, f"SELECT * FROM {t} WHERE household_id = ? ORDER BY position, id", hh)
                                          for t in ("accounts", "categories", "rules", "bills"))
    settings = dict(conn.execute("SELECT * FROM settings WHERE household_id = ?", (hh,)).fetchone())
    txs = _rows(conn, "SELECT id, account_id, date, description, amount, category_id, budget_month FROM transactions "
                      f"WHERE household_id = ? AND {BM} = ?", hh, month)
    blank = {"paycheck1": None, "paycheck2": None, "checking_start": None}
    spent = {b["id"]: b["spent"] for b in budget.compute(month, date.today(), categories, rules, accounts, txs, bills, blank, settings, {})["by_category"]}
    roll = _rollover(conn, hh, month, categories, rules, accounts, bills, settings)
    return [{"id": c["id"], "name": c["name"], "over": spent.get(c["id"], 0) - c["monthly_limit"] - roll.get(c["id"], 0)}
            for c in categories if c["counts"] and c["monthly_limit"] > 0]


def _days_in(month):
    y, m = map(int, month.split("-"))
    return calendar.monthrange(y, m)[1]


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
    # The balance typed in setup is what the card owed at the end of that month, bills and all, so
    # no purchase or bill dated in that month or before adds to it. Only what comes after adds on.
    start = {r[0]: r[1] for r in conn.execute(
        "SELECT account_id, MAX(substr(date, 1, 7)) FROM payments WHERE household_id = ? "
        "AND note = 'Starting balance' GROUP BY account_id", (hh,))}
    out = []
    for a in cards:
        bal = 0
        bf = a.get("balance_from")   # the day the balance was typed in: nothing dated before it changes it
        bm = bf[:7] if bf else None
        for m in months:
            if (m < bm) if bf else (m <= start.get(a["id"], "")):
                charges = 0
                carried, bal = bal, bal - paid.get((a["id"], m), 0)
                continue
            if m == bm:   # the month it was typed in: only what's dated that day or later
                due_ok = lambda b: min(b["due_day"], _days_in(m)) >= int(bf[8:])
                card_bills = sum(b["amount"] for b in bills if b["account_id"] == a["id"] and due_ok(b) and (m != month or paid_now.get(b["id"])))
                after = conn.execute(f"SELECT COALESCE(SUM(amount), 0) FROM transactions WHERE household_id = ? AND account_id = ? AND {BM} = ? AND date >= ?",
                                     (hh, a["id"], m, bf)).fetchone()[0]
                pay_after = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM payments WHERE household_id = ? AND account_id = ? AND date LIKE ? AND date >= ?",
                                         (hh, a["id"], m + "-%", bf)).fetchone()[0]
                charges = after + card_bills
                carried, bal = bal, bal + charges - pay_after
                continue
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


@router.put("/api/retire-prefs")
def put_retire_prefs(body: RetirePrefsIn, c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET ret_age = ?, ret_at = ?, ret_return = ? WHERE household_id = ?",
                 (body.ret_age, body.ret_at, body.ret_return, hh))
    conn.commit()
    return {"ok": True}


@router.put("/api/plan-prefs")
def put_plan_prefs(body: PlanPrefsIn, c=Depends(ctx)):
    """Checking right now (for the forecast) and the extra paid toward debt each month."""
    conn, hh = c
    conn.execute("UPDATE settings SET checking_now = ?, checking_asof = ?, debt_extra = ? WHERE household_id = ?",
                 (body.checking_now, date.today().isoformat() if body.checking_now is not None else None, body.debt_extra, hh))
    _mark_checking(conn, hh)
    conn.commit()
    return {"ok": True}


@router.put("/api/budget-prefs")
def put_budget_prefs(body: BudgetPrefsIn, c=Depends(ctx)):
    conn, hh = c
    conn.execute("UPDATE settings SET currency = ?, warn_at = ? WHERE household_id = ?", (body.currency, body.warn_at, hh))
    conn.commit()
    return {"ok": True}




@router.get("/api/export")
def export(request: Request, c=Depends(ctx)):
    """Everything in your household as one JSON file, so your data is never stuck in here.
    Needs a password typed in the last 15 minutes: it's the whole budget in one file."""
    auth.require_recent(request)
    conn, hh = c
    out = {"app": "budget", "schema": db.SCHEMA_VERSION, "exported": date.today().isoformat(),
           "household": conn.execute("SELECT name FROM households WHERE id = ?", (hh,)).fetchone()[0]}
    for table in ("accounts", "categories", "rules", "bills", "bill_marks", "transactions", "months", "settings",
                  "payments", "subscriptions", "found_dismissed", "incomes", "pay_parts", "income_log", "paychecks", "goals", "goal_log", "debts", "assets",
                  "retirement", "networth", "trips", "trip_pay"):
        rows = _rows(conn, f"SELECT * FROM {table} WHERE household_id = ?", hh)
        for r in rows:
            r.pop("household_id", None)
        out[table] = rows
    out["people"] = [r[0] for r in conn.execute("SELECT username FROM users WHERE household_id = ? ORDER BY username", (hh,))]
    name = f"budget-export-{date.today().isoformat()}.json"
    return Response(json.dumps(out, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/api/me/sign-out-others")
def sign_out_others(request: Request, c=Depends(ctx)):
    conn, _ = c
    auth.end_other_sessions(conn, request.state.user["id"], auth.session_token(request))
    return {"ok": True}




@router.put("/api/months/{month}")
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


@router.post("/api/checkin/{month}")
def checkin(month: str, body: CheckinIn, request: Request, c=Depends(ctx)):
    """Every balance as the bank shows it, in one go. Checking typed this month is today's
    balance (on a new month it's the starting number), savings are set, and each card gets a "Balance check" entry on the last day of
    the month before, so it owes exactly what was typed and new purchases add on top."""
    conn, hh = c
    month = _month(month)
    before = (date.fromisoformat(month + "-01") - timedelta(days=1)).isoformat()
    for b in body.savings + body.cards:
        _owned(conn, "accounts", b.id, hh)
    now = state(request, month, c)["overview"]
    owed = {o["account_id"]: o["owed"] for o in now["cards"]}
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
        elif body.checking is not None and month == date.today().strftime("%Y-%m") and not (
                conn.execute("SELECT checking_start FROM months WHERE household_id = ? AND month = ?", (hh, month)).fetchone() or [None])[0] is not None:
            # no number for the 1st yet (someone starting mid-month): checking is as of today. Anything
            # dated before today is history: it counts in spending but not in checking. Work back from
            # today's balance so what's already in the app from today on isn't counted twice.
            conn.execute("INSERT INTO months (household_id, month, checking_from) VALUES (?,?,?) "
                         "ON CONFLICT(household_id, month) DO UPDATE SET checking_from = excluded.checking_from",
                         (hh, month, date.today().isoformat()))
            again = state(request, month, c)["overview"]
            conn.execute("UPDATE months SET checking_start = ? WHERE household_id = ? AND month = ?",
                         (body.checking - again["take_home"] + again["income_earlier"] + again["from_checking"], hh, month))
        else:   # any other time: checking becomes the month's start only if it doesn't have one yet
            conn.execute("INSERT INTO months (household_id, month, checking_start) VALUES (?,?,?) "
                         "ON CONFLICT(household_id, month) DO UPDATE SET checking_start = COALESCE(months.checking_start, excluded.checking_start)",
                         (hh, month, body.checking))
        if body.checking is not None and month == date.today().strftime("%Y-%m"):
            conn.execute("UPDATE settings SET checking_now = ?, checking_asof = ? WHERE household_id = ?",
                         (body.checking, date.today().isoformat(), hh))
            _mark_checking(conn, hh)
        for b in body.savings:
            conn.execute("UPDATE accounts SET balance = ? WHERE id = ? AND household_id = ? AND kind IN ('emergency', 'hysa')",
                         (b.amount, b.id, hh))
        for b in body.cards:
            if b.amount != owed[b.id]:
                conn.execute("INSERT INTO payments (household_id, account_id, date, amount, note) VALUES (?,?,?,?,?)",
                             (hh, b.id, before, owed[b.id] - b.amount, "Balance check"))
    return {"ok": True}
