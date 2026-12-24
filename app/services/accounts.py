"""Accounts use cases."""
from ..domain import accounts
from ..repos import accounts as repo


def checking_account(conn, hh):
    """The id of the checking account the app uses when it adds something itself."""
    found = repo.first_checking(conn, hh)
    accounts.check_has_checking(found is not None)
    return found
