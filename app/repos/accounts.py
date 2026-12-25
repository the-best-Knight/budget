"""Accounts' SQL."""


def kind_of(conn, hh, account_id):
    """The account's kind (checking, credit, cash, emergency, hysa...). The account must exist in this household."""
    return conn.execute("SELECT kind FROM accounts WHERE id = ? AND household_id = ?", (account_id, hh)).fetchone()[0]


def first_checking(conn, hh):
    """The id of the household's first checking account, in its Setup order, or None."""
    row = conn.execute("SELECT id FROM accounts WHERE household_id = ? AND kind = 'checking' ORDER BY position, id LIMIT 1", (hh,)).fetchone()
    return row[0] if row else None


def savings_effect(conn, hh, account_id, amount, sign=1):
    """A purchase paid from a savings account takes `amount` off that account's balance (sign=1),
    or puts it back when the purchase is removed or changed (sign=-1). It can go below zero: an
    overdrawn account shows how far under it is, and an undo puts back exactly what was taken."""
    conn.execute("UPDATE accounts SET balance = balance - ? WHERE id = ? AND household_id = ? AND kind IN ('emergency', 'hysa')",
                 (sign * amount, account_id, hh))
