"""Spending: purchases, splits, Paid back and trips. Rules only; no web or database code."""
from ..errors import Conflict, DomainError


def check_split(total, amounts):
    """A split's parts must add up to the purchase's total, and every part needs an amount.
    Amounts are whole cents."""
    if sum(amounts) != total:
        raise DomainError(f"The parts need to add up to {total / 100:,.2f}.")
    if any(a == 0 for a in amounts):
        raise DomainError("Each part needs an amount.")


def check_trip_open(settled):
    """A settled trip's numbers are already in the budget, so it has to be opened again before they change."""
    if settled:
        raise Conflict("That trip is settled. Open it again first.")
