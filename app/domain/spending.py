"""Spending: purchases, splits, Paid back and trips. Rules only; no web or database code."""
from ..errors import Conflict, DomainError

PAID_BACK = "Paid back"   # the category for the part of a purchase someone pays you back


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


def trip_totals(trip):
    """A trip's cost (the part of its purchases being claimed) and what has been received so far, in cents.
    trip holds "purchases" (each with "claim") and "pays" (each with "amount")."""
    return sum(b["claim"] for b in trip["purchases"]), sum(p["amount"] for p in trip["pays"])


def settlement(name, received, cost):
    """What settling a trip adds. More came in than it cost: the extra is income. Less: the rest is your own
    spending, a checking purchase. Returns (difference, income source or None, purchase description or None)."""
    diff = received - cost
    income = name[:52].rstrip() + " (extra)" if diff > 0 else None
    purchase = name[:90].rstrip() + " (not paid back)" if diff < 0 else None
    return diff, income, purchase
