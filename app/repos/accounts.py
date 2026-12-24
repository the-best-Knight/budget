"""Accounts' SQL."""


def kind_of(conn, hh, account_id):
    """The account's kind (checking, credit, cash, emergency, hysa...). The account must exist in this household."""
    return conn.execute("SELECT kind FROM accounts WHERE id = ? AND household_id = ?", (account_id, hh)).fetchone()[0]


def first_checking(conn, hh):
    """The id of the household's first checking account, in its Setup order, or None."""
    row = conn.execute("SELECT id FROM accounts WHERE household_id = ? AND kind = 'checking' ORDER BY position, id LIMIT 1", (hh,)).fetchone()
    return row[0] if row else None
