"""Spending use cases."""
from datetime import date

from ..domain import rules, spending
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


def check_purchases_unlocked(conn, hh, ids, what):
    """Before purchases are changed or removed together: none may be on a settled trip.
    what: how the message starts, like "That import has purchases from"."""
    ids = set(ids)
    spending.check_settled_trips(list(dict.fromkeys(p["trip"] for p in repo.settled_purchases(conn, hh) if p["id"] in ids)), what)


def check_added_purchase(conn, hh, row_id):
    """Before a purchase is removed, or its amount or trip changes: settling a trip mustn't have added it."""
    spending.check_added_by_settling(repo.trip_that_added_purchase(conn, hh, row_id), "purchase")


def check_added_income(conn, hh, income_id):
    """Before logged income is removed or its amount changes: settling a trip mustn't have added it."""
    spending.check_added_by_settling(repo.trip_that_added_income(conn, hh, income_id), "income")


def check_category_change(conn, hh, category_id, name=None, counts=True):
    """Before a category is removed or changed: a trip's cost is what sits in Paid back, so a category with a
    settled trip's purchases can't become Paid back or stop being it. No name means it's being removed."""
    old = repo.category(conn, hh, category_id)
    if spending.is_claimed(old["name"], old["counts"]) != spending.is_claimed(name, counts):
        spending.check_settled_trips(list(dict.fromkeys(p["trip"] for p in repo.settled_purchases(conn, hh) if p["category_id"] == category_id)),
                                     "That category has purchases from")


def purchases_since(conn, hh, day):
    """Purchases that count in the budget from `day` on, for finding the ones that repeat. One that a store
    rule files under Not spending doesn't count either."""
    store_rules, left_out = repo.rules(conn, hh), repo.not_counting(conn, hh)
    return [p for p in repo.purchases_since(conn, hh, day)
            if rules.categorize(p["description"], p["category_id"], store_rules) not in left_out]


def leave_out_of_budget(conn, hh, ids):
    """Move purchases to Not spending, because a bill now counts that money. Runs inside the caller's transaction."""
    if ids:
        category = repo.not_spending_category(conn, hh)
        for row_id in ids:
            repo.set_category(conn, hh, row_id, category)
