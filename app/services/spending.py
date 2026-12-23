"""Spending use cases."""
from ..domain import spending
from ..repos import spending as repo
from ..repos.common import check_owned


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
