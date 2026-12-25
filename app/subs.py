"""Subscriptions: turning charges into purchases. When each one charges and what it costs per month
are rules in app/domain/subscriptions.py, also reachable here for older callers."""
from .domain.subscriptions import EVERY, PER_MONTH, charges_in, next_charge, per_month  # noqa: F401
from .repos import accounts as accounts_repo


def post_charges(conn, hh, month, today):
    """Add a purchase for each active subscription charge in `month` up to today, once. A charge
    that was posted and then deleted by hand stays deleted (sub_charges remembers it)."""
    if month > today.strftime("%Y-%m"):
        return 0
    added = 0
    for s in conn.execute("SELECT * FROM subscriptions WHERE household_id = ? AND active = 1", (hh,)).fetchall():
        for d in charges_in(s, month):
            if d > today:
                continue
            cur = conn.execute("INSERT OR IGNORE INTO sub_charges (sub_id, date) VALUES (?, ?)", (s["id"], d.isoformat()))
            if cur.rowcount:
                conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, category_id) "
                             "VALUES (?,?,?,?,?,?)", (hh, s["account_id"], d.isoformat(), s["name"], s["amount"], s["category_id"]))
                accounts_repo.savings_effect(conn, hh, s["account_id"], s["amount"])
                added += 1
    if added:
        conn.commit()
    return added
