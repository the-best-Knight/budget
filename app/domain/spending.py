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


def check_trip_removable(settled, purchases):
    """A trip can go only when it's open and empty. Without it, its purchases would sit in Paid back, out of
    the budget, and what settling it added would stay behind. purchases: how many the trip has."""
    check_trip_open(settled)
    if purchases == 1:
        raise Conflict("This trip still has a purchase, and removing the trip would leave it out of your budget. "
                       "Open it in Purchases and pick \u201cNot on a trip\u201d first.")
    if purchases:
        raise Conflict(f"This trip still has {purchases} purchases, and removing the trip would leave them out of your budget. "
                       "Open each one in Purchases and pick \u201cNot on a trip\u201d first.")


def check_month_removable(settled_trips):
    """Removing a month takes out everything in it, so a settled trip's numbers would change behind the lock.
    settled_trips: the names of the settled trips with something in that month."""
    if len(settled_trips) == 1:
        raise Conflict(f"That month has money from {settled_trips[0]}, a settled trip. Open the trip again first, then remove the month.")
    if settled_trips:
        raise Conflict(f"That month has money from settled trips: {', '.join(settled_trips)}. Open them again first, then remove the month.")


def check_settled_trips(names, what):
    """A change that would reach into settled trips waits until they're open again. names: those trips.
    what: how the message starts, like "That import has purchases from"."""
    if len(names) == 1:
        raise Conflict(f"{what} {names[0]}, a settled trip. Open the trip again first.")
    if names:
        raise Conflict(f"{what} settled trips: {', '.join(names)}. Open them again first.")


def check_added_by_settling(name, what):
    """What settling a trip added stays as it is while the trip is settled; opening the trip takes it back out.
    name: the trip that added it, or None. what: "purchase" or "income"."""
    if name:
        raise Conflict(f"That {what} was added when {name} was settled. Open the trip again first, and it comes back out.")


def is_claimed(category_name, counts):
    """Whether money in this category is being claimed: only Paid back, which doesn't count in the budget."""
    return category_name == PAID_BACK and not counts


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
