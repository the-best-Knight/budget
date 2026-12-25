"""Income use cases."""
from ..repos import income as repo


def logged_month(conn, hh, income_id):
    """The month (YYYY-MM) a logged income counts in, or None if it isn't there."""
    return repo.logged_month(conn, hh, income_id)
