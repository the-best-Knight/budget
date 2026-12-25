"""Planning math for goals and debts, worked out once here so the page only shows it.

Money is in cents. A goal's due is a month (YYYY-MM) or None; a debt's apr is the yearly rate in
hundredths of a percent (2499 is 24.99%)."""
import math
from datetime import date


def _js_round(x: float) -> int:
    """Half up, as the page's Math.round did (Python's round() goes to the even number)."""
    return math.floor(x + 0.5)


def months_until(due: str | None, today: date):
    """Months from this month to the due month, at least 1. None with no due month."""
    if not due:
        return None
    return max(1, (int(due[:4]) - today.year) * 12 + (int(due[5:7]) - today.month))


def goal_need(goal: dict, today: date):
    """What the goal needs set aside each month to reach its target by its due month, rounded up.
    None when it has no due month; 0 once it's reached."""
    n = months_until(goal.get("due"), today)
    if not n:
        return None
    left = max(0, (goal.get("target") or 0) - (goal.get("saved") or 0))
    return -(-left // n)


def goals_need(goals: list, today: date) -> int:
    """All goals' monthly needs together."""
    return sum(goal_need(g, today) or 0 for g in goals)


def payoff(debts: list, extra: int, order: str):
    """Paying the minimums plus `extra` a month, the leftover going to one debt at a time:
    smallest balance first ("snowball") or highest interest first ("avalanche").
    Returns months to debt-free (None past 50 years), the interest paid, and each debt in the
    order it's paid off with the month it's done. None when nothing is owed."""
    rows = [{"name": d["name"], "bal": d["balance"], "apr": d.get("apr") or 0, "min": d.get("minimum") or 0, "done": None}
            for d in debts if d["balance"] > 0]
    if not rows:
        return None
    if order == "snowball":
        rows.sort(key=lambda d: d["bal"])
    else:
        rows.sort(key=lambda d: (-d["apr"], d["bal"]))
    budget = sum(d["min"] for d in rows) + (extra or 0)
    interest = m = 0
    while any(d["bal"] > 0 for d in rows) and m < 600:
        m += 1
        pool = budget
        for d in rows:
            if d["bal"] > 0:
                i = _js_round(d["bal"] * d["apr"] / 10000 / 12)
                d["bal"] += i
                interest += i
        for d in rows:
            if d["bal"] > 0:
                p = min(d["min"], d["bal"], pool)
                d["bal"] -= p
                pool -= p
        for d in rows:   # the rest goes to the target, in order
            if d["bal"] > 0 and pool > 0:
                p = min(d["bal"], pool)
                d["bal"] -= p
                pool -= p
        for d in rows:
            if d["bal"] <= 0 and d["done"] is None:
                d["done"] = m
    return {"months": None if m >= 600 else m, "interest": interest, "order": [{"name": d["name"], "done": d["done"]} for d in rows]}
