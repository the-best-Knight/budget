"""Planning math: when paychecks land, and what checking looks like over the next weeks.
Dates are date objects or ISO strings; amounts are cents."""
import calendar
from datetime import date, timedelta

from .subscriptions import charges_in


def _month_days(y, m):
    return calendar.monthrange(y, m)[1]


def paydays(income, month):
    """Every payday of `income` in `month` ('YYYY-MM')."""
    y, m = map(int, month.split("-"))
    dim = _month_days(y, m)
    if income["schedule"] == "irregular":
        return []   # paid by the job: no paydays to predict
    if income["schedule"] == "monthly":
        return [date(y, m, min(income["day1"], dim))]
    if income["schedule"] == "semimonthly":
        days = sorted({min(income["day1"], dim), min(income["day2"] or 15, dim)})
        return [date(y, m, d) for d in days]
    step = 14 if income["schedule"] == "biweekly" else 7
    anchor = date.fromisoformat(income["anchor"])
    first = date(y, m, 1)
    d = anchor + timedelta(days=((first - anchor).days + step - 1) // step * step)
    out = []
    while d.month == m and d.year == y:
        out.append(d)
        d += timedelta(days=step)
    return out


# ---------- paid by the hour ----------
DEFAULT_KEEP = 9235   # what's left after Social Security and Medicare (7.65%), until real checks say otherwise
PERIOD_WEEKS = {"weekly": 1, "biweekly": 2, "semimonthly": 52 / 24, "monthly": 52 / 12, "irregular": 1}


def keep_share(inc):
    """Share of gross pay kept after taxes, in hundredths of a percent."""
    return inc.get("keep_pct") or DEFAULT_KEEP


def hourly_estimate(inc, shifts):
    """Estimate one paycheck from the hours of each day worked. Hours past 40 a week (spread
    over the pay period) are paid at time and a half. Hours are in hundredths, money in cents."""
    hours = sum(max(0, x) for x in shifts)
    over = max(0, hours - round(4000 * PERIOD_WEEKS[inc["schedule"]]))
    gross = round(inc["hourly_rate"] * (hours + over / 2) / 100)
    return {"hours": hours, "overtime": over, "gross": gross, "net": round(gross * keep_share(inc) / 10000)}


def _months_from(start, end):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield f"{y}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def forecast(start_balance, as_of, incomes, bills, subs, kinds, days=30, amounts=None, skip=(), with_start=False):
    """Day-by-day checking balance from `as_of` for `days` days: paydays in, bills and
    subscriptions paid from checking out. Returns the list of events with the running balance,
    the lowest point and the balance just before the next payday. `skip` holds (name, date)
    pairs that already happened; with_start counts events on `as_of` itself."""
    end = as_of + timedelta(days=days)
    events = []
    for mo in _months_from(as_of, end):
        y, m = map(int, mo.split("-"))
        for inc in incomes:
            for d in paydays(inc, mo):
                amt = (amounts or {}).get((inc.get("id"), d.isoformat()), inc["amount"])   # an hourly estimate, when there is one
                events.append((d, 0, inc["name"], amt, "pay-est" if inc.get("varies") or inc.get("hourly_rate") else "pay"))
        for b in bills:
            if kinds.get(b["account_id"]) == "checking":
                events.append((date(y, m, min(b["due_day"], _month_days(y, m))), 1, b["name"], -b["amount"], "bill"))
        for s in subs:
            if s["active"] and kinds.get(s["account_id"]) == "checking":
                for d in charges_in(s, mo):
                    events.append((d, 1, s["name"], -s["amount"], "sub"))
    events = sorted(e for e in events if (as_of <= e[0] if with_start else as_of < e[0]) and e[0] <= end
                    and (e[2], e[0].isoformat()) not in skip)
    bal, low, out, before_pay = start_balance, (start_balance, as_of), [], None
    for d, _, name, amt, kind in events:
        if kind.startswith("pay") and before_pay is None:
            before_pay = {"date": d.isoformat(), "balance": bal}
        bal += amt
        if bal < low[0]:
            low = (bal, d)
        out.append({"date": d.isoformat(), "name": name, "amount": amt, "kind": kind, "balance": bal})
    return {"events": out, "lowest": {"balance": low[0], "date": low[1].isoformat()},
            "before_payday": before_pay, "end_balance": bal}


def safe_to_spend(fc, today, save_left, cards, budget_left=None, buckets=()):
    """What checking can spend between today and the next payday (or the end of the month when no
    payday is in the forecast), as a list of lines that add up to it.

    fc: the checking forecast (forecast() plus "now"). Bills and subscriptions from checking that come
    before the next payday are taken off. save_left: what's still planned to go to savings this
    month; with more paydays left this month, this pay period sets aside its share. cards: what
    checking will pay on each card, [{"name", "amount"}]. buckets: money in checking that's set aside for
    something, [{"name", "amount"}]. budget_left: what's left in this month's
    budget. When given, the number is the smaller of the cash in checking and the budget's share for
    these days, so it never says there's money to spend that the budget doesn't have."""
    events = fc["events"]
    pay = next((e for e in events if e["kind"].startswith("pay")), None)
    month_end = date(today.year, today.month, _month_days(today.year, today.month))
    until = date.fromisoformat(pay["date"]) if pay else month_end
    lines = [{"name": "Checking now", "amount": fc["now"], "kind": "start"}]
    for e in events:
        if e is pay or (pay is None and date.fromisoformat(e["date"]) > until):
            break
        lines.append({"name": e["name"], "amount": e["amount"], "kind": e["kind"], "date": e["date"]})
    later_pays = sum(1 for e in events if e["kind"].startswith("pay") and today < date.fromisoformat(e["date"]) <= month_end)
    share = round(save_left / (1 + later_pays))   # this pay period, plus one for each payday left this month
    if share > 0:
        lines.append({"name": "Planned savings", "amount": -share, "kind": "save"})
    for c in cards:
        if c["amount"] > 0:
            lines.append({"name": c["name"], "amount": -c["amount"], "kind": "card"})
    lines += [{"name": b["name"], "amount": -b["amount"], "kind": "bucket"} for b in buckets if b["amount"] > 0]
    cash = sum(x["amount"] for x in lines)
    days = max(1, (until - today).days + (0 if pay else 1))   # payday itself is the next pay period
    budget = None
    if budget_left is not None:   # an even share of what's left this month, for the days until payday
        month_days = (month_end - today).days + 1
        budget = budget_left if budget_left <= 0 else round(budget_left * min(1, days / month_days))
    total, limit = (budget, "budget") if budget is not None and budget < cash else (cash, "cash")
    return {"amount": total, "cash": cash, "budget": budget, "limit": limit, "until": until.isoformat(),
            "payday": bool(pay), "days": days, "per_day": round(total / days) if total > 0 else 0, "lines": lines}


# ---------- retirement ----------
def contributions(acct, pct=None):
    """(yours, employer) per month in cents. With a base pay, yours is a percent of it.
    BRS matching (TSP): 1% automatic, then 100% of the first 3% you put in and 50% of the next 2%."""
    pct = acct["pct"] if pct is None else pct
    base = acct["base_pay"]
    yours = round(base * pct / 10000) if base else acct["monthly"]
    if not base or acct["match"] == "none":
        return yours, 0
    if acct["match"] == "brs":
        match = min(pct, 300) + min(max(pct - 300, 0), 200) / 2
        return yours, round(base * (100 + match) / 10000)
    return yours, round(base * min(pct, acct["match_pct"]) / 10000)


def full_match_pct(acct):
    """The percent you need to put in to get all of the employer's match, or None."""
    if not acct["base_pay"] or acct["match"] == "none":
        return None
    return 500 if acct["match"] == "brs" else acct["match_pct"]


def grow(balance, monthly, months, yearly_rate):
    """Balance after `months` of monthly contributions at a yearly rate (hundredths of a percent)."""
    r = yearly_rate / 10000 / 12
    if r == 0:
        return balance + monthly * months
    f = (1 + r) ** months
    return round(balance * f + monthly * (f - 1) / r)


def retirement(accounts, settings):
    out = {"accounts": [], "monthly_you": 0, "monthly_employer": 0, "projection": None}
    for a in accounts:
        yours, emp = contributions(a)
        need = full_match_pct(a)
        missed = 0
        if need is not None and a["pct"] < need:
            missed = contributions(a, need)[1] - emp
        out["accounts"].append({"id": a["id"], "yours": yours, "employer": emp, "full_match_at": need, "missed": missed})
        out["monthly_you"] += yours
        out["monthly_employer"] += emp
    age, at, rate = settings.get("ret_age"), settings.get("ret_at") or 60, settings.get("ret_return") or 0
    if age and at > age and accounts:
        months = (at - age) * 12
        def total(extra_pct=0):
            s = 0
            for a in accounts:
                y, e = contributions(a, a["pct"] + extra_pct if a["base_pay"] else None)
                s += grow(a["balance"], y + e, months, rate)
            return s
        years = [{"age": age + y, "balance": sum(grow(a["balance"], sum(contributions(a)), y * 12, rate) for a in accounts)}
                 for y in range(0, at - age + 1)]
        plus = total(100) if any(a["base_pay"] for a in accounts) else None
        out["projection"] = {"at": at, "years": at - age, "total": total(), "plus_one": plus, "by_year": years}
    return out
