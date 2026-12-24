"""Accounts: checking, savings, cards, and moving money between them. Rules only; no web or database code."""
from ..errors import Conflict, DomainError

# Paying with one of these takes the money out of that savings balance, not this month's budget.
SAVINGS_KINDS = {"emergency": "emergency", "hysa": "savings"}   # account kind -> settings column


def check_bucket_account(kind):
    """A bucket (money set aside) is kept in checking or a savings account."""
    if kind not in ("checking", *SAVINGS_KINDS):
        raise DomainError("Keep a bucket in checking or a savings account.")


def check_has_checking(found):
    """Something the app adds to checking needs a checking account to go in."""
    if not found:
        raise Conflict("This needs a checking account, and you don't have one. Add one in Setup first, then try again.")


def check_payment(to_kind, from_kind, same_account, amount):
    """A payment either pays a card, or moves money between checking and a savings account.

    to_kind: the kind of account the money goes to. from_kind: the kind it comes from, or None
    when no source is picked (that means checking). same_account: the source and destination are
    the same account. amount: whole cents."""
    if from_kind == "credit" or same_account:
        raise DomainError("A card can only be paid from checking, cash or savings.")
    if to_kind != "credit" and (amount <= 0 or (to_kind == "checking") == (from_kind in (None, "checking"))):
        # a move between checking and savings: one side is checking, the other isn't
        raise DomainError("Move money between checking and a savings account.")
