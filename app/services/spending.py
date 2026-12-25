"""Spending use cases."""
from datetime import date

from ..domain import spending
from ..repos import spending as repo
from ..repos.common import check_owned
from . import accounts as accounts_service
from . import income as income_service


def split_purchase(conn, hh, row_id, parts):
    """Split one purchase across categories, or change or undo a split. parts is a list of
    (amount in cents, category_id or None). Each part is its own row (same store, date and card),
    so budgets, reports and card balances need nothing special. One part puts it back together.
    Returns the id of the purchase's first part."""
    check_owned(conn, "transactions", row_id, hh)
    tx = repo.purchase(conn, hh, row_id)
    root = tx["split_id"] or tx["id"]
    total = sum(r["amount"] for r in repo.split_group(conn, hh, root))
    spending.check_split(total, [amount for amount, _ in parts])
    for _, cat in parts:
        check_owned(conn, "categories", cat, hh)
    spending.check_trip_open(repo.trip_settled(conn, repo.trip_of(conn, root)))
    with conn:   # same total on the same card, so savings balances don't change
        repo.save_split(conn, hh, root, parts)
    return root


def settle_trip(conn, hh, trip_id):
    """All the money for a trip is in. What came in past the cost is income. What wasn't covered is your own
    spending, so it goes in as a checking purchase: the card owes the whole trip and the budget left it out.
    Returns the difference (received minus cost) in cents."""
    check_owned(conn, "trips", trip_id, hh)
    spending.check_trip_open(repo.trip_settled(conn, trip_id))
    t = next(x for x in repo.trips(conn, hh) if x["id"] == trip_id)
    diff, income, purchase = spending.settlement(t["name"], t["received"], t["cost"])
    today = date.today().isoformat()
    checking = accounts_service.checking_account(conn, hh) if purchase else None
    with conn:
        inc = repo.add_income(conn, hh, today, diff, income) if income else None
        tx = repo.add_app_purchase(conn, hh, checking, today, purchase, -diff) if purchase else None
        repo.mark_trip_settled(conn, hh, trip_id, today, inc, tx)
    return diff


def open_trip(conn, hh, trip_id):
    """Undo settling: what it added comes back out."""
    check_owned(conn, "trips", trip_id, hh)
    with conn:
        repo.undo_trip_settlement(conn, hh, trip_id)


def delete_trip(conn, hh, trip_id):
    """Remove a trip that was never used or has been emptied. Money logged as paid to you for it goes too."""
    check_owned(conn, "trips", trip_id, hh)
    spending.check_trip_removable(repo.trip_settled(conn, trip_id), repo.trip_purchase_count(conn, hh, trip_id))
    with conn:
        repo.delete_trip(conn, hh, trip_id)


def check_month_removable(conn, hh, month):
    """Before a month is removed: nothing in it may belong to a settled trip."""
    spending.check_month_removable([t["name"] for t in repo.settled_trips(conn, hh, month)
                                    if t["in_month"] or income_service.logged_month(conn, hh, t["income_id"]) == month])
