"""Finding bills: spotting charges that repeat in the purchases already here, so they can be suggested
as a bill or a subscription. Rules only; no web or database code. Dates are ISO strings (YYYY-MM-DD);
amounts are cents. Nothing is added without someone saying yes."""
import re
from collections import Counter
from datetime import date, timedelta

from .subscriptions import _in_month, next_charge

LOOK_BACK = 400   # days of purchases to look through
# How often: days allowed between two charges, how many charges it takes, and how late the next one can be
# before it looks canceled. Yearly isn't here: three of those would take two years of purchases.
RHYTHMS = {"week": (6, 8, 4, 4), "month": (26, 36, 3, 10), "quarter": (84, 98, 3, 14)}
MOST = 5   # suggestions shown at once


def store_key(description):
    """A store's name without the parts that change from one charge to the next: "SPOTIFY P2A9F3 #12" is "spotify"."""
    words = re.split(r"[^a-z0-9]+", description.lower().replace("'", "").replace("\u2019", ""))
    return " ".join(w for w in words if w and not any(ch.isdigit() for ch in w))


def _close(a, b):
    return abs(a - b) <= max(a, b) * 0.02


def _same_price(charges):
    """The charges of one store grouped by exact price, so Prime stands apart from everything else bought at Amazon."""
    groups = {}
    for c in charges:
        groups.setdefault(c["amount"], []).append(c)
    return list(groups.values())


def _repeats(charges, today):
    """(how often, the charges that repeat) for charges in date order, or None."""
    days = [date.fromisoformat(c["date"]) for c in charges]
    for every, (low, high, needed, late) in RHYTHMS.items():
        start = len(charges) - 1
        while start > 0 and low <= (days[start] - days[start - 1]).days <= high:
            start -= 1
        if len(charges) - start >= needed and (today - days[-1]).days <= high + late:
            return every, charges[start:]
    return None


def _usual_day(charges):
    """The day of the month it usually lands on. A weekend can push one charge back a day or two."""
    days = Counter(int(c["date"][8:]) for c in charges)
    top = max(days.values())
    return next(int(c["date"][8:]) for c in reversed(charges) if days[int(c["date"][8:])] == top)


def _like_a_bill(every, run, charges):
    """Whether a run of charges looks like a bill and not a store someone happens to visit. It lands on about the
    same day each time. When the price moves, like a power bill's, nothing else was bought there (or it's five in
    a row) and it never more than doubles. A weekly price can't move, or the Saturday groceries would count."""
    day = _usual_day(run)
    if every != "week" and any(_days_apart(int(c["date"][8:]), day) > 5 for c in run):
        return False
    prices = [c["amount"] for c in run]
    return _close(min(prices), max(prices)) or \
        (every != "week" and max(prices) <= min(prices) * 2 and (len(run) == len(charges) or len(run) >= 5))


def _days_apart(a, b):
    """Between two days of the month, where the 31st and the 1st are neighbors."""
    return min(abs(a - b), 31 - abs(a - b))


def _next(every, last, day, today):
    """The next charge that hasn't happened yet, so adding it never repeats a purchase that's already here."""
    first = last if every == "week" else _in_month(last.year, last.month, day)
    return next_charge({"every": every, "start_date": first.isoformat()},
                       max(today, last + timedelta(days=RHYTHMS[every][0] - 6 if every != "week" else 4)))


def _already_there(found, key, bills, subs):
    """A bill or subscription for this is already in the app, under this name or for the same money on the same days."""
    for x in [*bills, *subs]:
        name = store_key(x["name"])
        if name and (f" {name} " in f" {key} " or f" {key} " in f" {name} "):
            return True
    if any(s["every"] == found["every"] and _close(abs(s["amount"]), found["amount"]) for s in subs):
        return True
    return found["every"] == "month" and any(
        _close(b["amount"], found["amount"]) and _days_apart(b["due_day"], found["due_day"]) <= 5
        for b in bills)


def find(purchases, bills, subs, dismissed, today):
    """Charges that repeat and aren't a bill or subscription yet, biggest first.

    purchases: [{"id", "date", "description", "amount", "account_id", "category_id"}], a split one as a single row.
    dismissed: the keys someone already said no to."""
    stores = {}
    for p in sorted(purchases, key=lambda p: (p["date"], p["id"])):
        key = store_key(p["description"])
        if key and p["amount"] > 0:
            stores.setdefault(key, []).append(p)
    out = []
    for key, charges in stores.items():
        hit = _repeats(charges, today)
        hits = [hit] if hit and _like_a_bill(*hit, charges) else \
            [h for h in (_repeats(g, today) for g in _same_price(charges)) if h and _like_a_bill(*h, charges)]
        for every, run in hits:
            last, day = run[-1], _usual_day(run)
            found = {"key": f"{key}|{every}", "name": last["description"][:60], "amount": last["amount"],
                     "varies": min(c["amount"] for c in run) != max(c["amount"] for c in run), "every": every, "due_day": day,
                     "next_date": _next(every, date.fromisoformat(last["date"]), day, today).isoformat(),
                     "last_date": last["date"], "count": len(run), "account_id": last["account_id"],
                     "category_id": last["category_id"], "ids": [c["id"] for c in run]}
            if found["key"] not in dismissed and not _already_there(found, key, bills, subs):
                out.append(found)
    seen, one_each = set(), []   # two prices at one store on the same rhythm: only the bigger one
    for f in sorted(out, key=lambda f: (-f["amount"], f["key"])):
        if f["key"] not in seen:
            seen.add(f["key"])
            one_each.append(f)
    return one_each[:MOST]
