"""Bills and subscriptions: turning the charges that are due into purchases, and finding the ones that
aren't in the app yet."""
from datetime import timedelta

from ..domain import found_bills
from ..domain.subscriptions import charges_in
from ..errors import DomainError, NotFound
from ..repos import subscriptions as repo
from . import spending as spending_service


def post_due_charges(conn, hh, month, today) -> int:
    """Add a purchase for each active subscription charge in `month` up to today, once. A charge
    that was posted and then deleted by hand stays deleted. Returns how many were added."""
    if month > today.strftime("%Y-%m"):
        return 0
    added = 0
    for s in repo.active(conn, hh):
        for d in charges_in(s, month):
            if d <= today and repo.mark_charged(conn, s["id"], d):
                repo.add_purchase(conn, hh, s, d)
                added += 1
    if added:
        conn.commit()
    return added


def _find(conn, hh, today, dismissed):
    purchases = spending_service.purchases_since(conn, hh, (today - timedelta(days=found_bills.LOOK_BACK)).isoformat())
    return purchases, found_bills.find(purchases, *repo.bills_and_subscriptions(conn, hh), dismissed, today)


def found(conn, hh, today) -> list:
    """Repeating charges to suggest as a bill or subscription. Looking changes nothing."""
    return [{k: v for k, v in f.items() if k != "ids"} for f in _find(conn, hh, today, repo.dismissed(conn, hh))[1]]


def add_found(conn, hh, key, kind, today) -> dict:
    """Someone said yes to a suggestion. As a subscription it starts with the next charge, since the past ones
    are already purchases. As a bill, this month's purchase moves to Not spending: the bill counts that money now."""
    purchases, suggestions = _find(conn, hh, today, repo.dismissed(conn, hh))
    f = next((x for x in suggestions if x["key"] == key), None)
    if f is None:
        raise NotFound("That suggestion is out of date. Reload the page and try again.")
    if kind == "bill" and f["every"] != "month":
        raise DomainError("Only something that charges every month can be a bill. Add it as a subscription.")
    with conn:
        if kind == "subscription":
            return {"id": repo.add_subscription(conn, hh, f["name"], f["amount"], f["every"], f["next_date"], f["account_id"], f["category_id"]),
                    "moved": 0}
        this_month = [p["id"] for p in purchases if p["id"] in set(f["ids"]) and p["month"] == today.strftime("%Y-%m")]
        spending_service.leave_out_of_budget(conn, hh, this_month)
        return {"id": repo.add_bill(conn, hh, f["name"], f["amount"], f["due_day"], f["account_id"]), "moved": len(this_month)}


def dismiss_found(conn, hh, key) -> None:
    """Someone said no. It isn't suggested again."""
    with conn:
        repo.dismiss(conn, hh, key)


def undismiss_found(conn, hh, key) -> None:
    with conn:
        repo.undismiss(conn, hh, key)


def bills_and_marks(conn, hh, today) -> tuple:
    """Every bill, and what's been marked paid (or not) in the months today and tomorrow fall in."""
    months = {d.strftime("%Y-%m") for d in (today, today + timedelta(days=1))}
    return repo.bills(conn, hh), {m: repo.paid_marks(conn, hh, m) for m in months}
