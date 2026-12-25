"""Subscriptions: turning charges into purchases. When each one charges and what it costs per month
are rules in app/domain/subscriptions.py, also reachable here for older callers."""
from .domain.subscriptions import EVERY, PER_MONTH, charges_in, next_charge, per_month  # noqa: F401
from .services.subscriptions import post_due_charges


def post_charges(conn, hh, month, today):
    """Older name for services.subscriptions.post_due_charges."""
    return post_due_charges(conn, hh, month, today)
