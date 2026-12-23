"""Subscriptions: when each one charges and what it costs per month. Rules only; no web or database
code. Dates are ISO strings (YYYY-MM-DD); amounts are cents."""
import calendar
from datetime import date, timedelta


EVERY = {"week": None, "month": 1, "quarter": 3, "year": 12}   # months between charges (week is special)
PER_MONTH = {"week": 52 / 12, "month": 1, "quarter": 1 / 3, "year": 1 / 12}


def _d(s):
    return date.fromisoformat(s)


def _in_month(y, m, day):
    """The given day in that month, or its last day when the month is shorter (a charge on the 31st)."""
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def charges_in(sub, month):
    """Every charge date of `sub` that falls in `month` ('YYYY-MM'), on or after its first charge."""
    first = _d(sub["start_date"])
    y, m = map(int, month.split("-"))
    if (y, m) < (first.year, first.month):
        return []
    if sub["every"] == "week":
        lo, hi = date(y, m, 1), _in_month(y, m, 31)
        d = first + timedelta(days=max(0, -(-(lo - first).days // 7)) * 7)
        out = []
        while d <= hi:
            out.append(d)
            d += timedelta(days=7)
        return out
    gap = (y - first.year) * 12 + (m - first.month)
    return [_in_month(y, m, first.day)] if gap % EVERY[sub["every"]] == 0 else []


def next_charge(sub, today):
    """The first charge on or after `today`."""
    first = _d(sub["start_date"])
    if first >= today:
        return first
    if sub["every"] == "week":
        return first + timedelta(days=-(-(today - first).days // 7) * 7)
    y, m = today.year, today.month
    for _ in range(14):  # a yearly charge is never more than 13 months away
        for d in charges_in(sub, f"{y}-{m:02d}"):
            if d >= today:
                return d
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return None


def per_month(sub):
    return round(sub["amount"] * PER_MONTH[sub["every"]])
