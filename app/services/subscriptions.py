"""Subscriptions: turning the charges that are due into purchases."""
from ..domain.subscriptions import charges_in
from ..repos import subscriptions as repo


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
