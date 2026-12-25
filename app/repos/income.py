"""Income's SQL."""


def logged_month(conn, hh, income_id):
    """The month (YYYY-MM) a logged income counts in, or None if it isn't there."""
    row = conn.execute("SELECT substr(date, 1, 7) FROM income_log WHERE id = ? AND household_id = ?", (income_id, hh)).fetchone()
    return row[0] if row else None
