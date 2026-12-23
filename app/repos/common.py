"""Checks every repository shares."""
from ..errors import NotFound

# Tables a row id can be checked against. A fixed list, because the name goes into the SQL text.
_TABLES = {"accounts", "bills", "categories", "debts", "goals", "imports", "incomes", "payments",
           "retirement", "rules", "subscriptions", "transactions", "trips", "assets"}


def check_owned(conn, table, row_id, hh):
    """The row exists and belongs to this household. None means "not set" and passes."""
    if row_id is None:
        return
    if table not in _TABLES:
        raise ValueError(f"unknown table {table}")
    if not conn.execute(f"SELECT 1 FROM {table} WHERE id = ? AND household_id = ?", (row_id, hh)).fetchone():
        raise NotFound()
