"""Accounts' SQL."""


def kind_of(conn, hh, account_id):
    """The account's kind (checking, credit, cash, emergency, hysa...). The account must exist in this household."""
    return conn.execute("SELECT kind FROM accounts WHERE id = ? AND household_id = ?", (account_id, hh)).fetchone()[0]
