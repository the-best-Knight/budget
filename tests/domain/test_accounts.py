"""Moving-money rules, with no database or web request."""
import pytest

from app.domain import accounts
from app.errors import Conflict, DomainError


def test_buckets_live_in_checking_or_savings():
    for kind in ("checking", "emergency", "hysa"):
        accounts.check_bucket_account(kind)
    for kind in ("credit", "cash"):
        with pytest.raises(DomainError, match="Keep a bucket"):
            accounts.check_bucket_account(kind)


def test_a_card_is_paid_from_checking_cash_or_savings():
    for src in (None, "checking", "cash", "hysa", "emergency"):
        accounts.check_payment("credit", src, False, 5000)
    with pytest.raises(DomainError, match="A card can only be paid"):
        accounts.check_payment("credit", "credit", False, 5000)


def test_an_account_cant_pay_itself():
    with pytest.raises(DomainError, match="A card can only be paid"):
        accounts.check_payment("hysa", "hysa", True, 5000)


def test_a_move_goes_between_checking_and_savings():
    accounts.check_payment("hysa", None, False, 5000)        # no source means checking
    accounts.check_payment("checking", "emergency", False, 5000)
    for to, src in (("hysa", "emergency"), ("checking", "checking"), ("checking", None)):
        with pytest.raises(DomainError, match="Move money between"):
            accounts.check_payment(to, src, False, 5000)


def test_a_move_needs_a_positive_amount():
    with pytest.raises(DomainError, match="Move money between"):
        accounts.check_payment("hysa", None, False, 0)


def test_adding_to_checking_needs_a_checking_account():
    accounts.check_has_checking(True)
    with pytest.raises(Conflict, match="checking account"):
        accounts.check_has_checking(False)
