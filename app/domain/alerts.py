"""Phone alerts: what's worth a heads-up, and the words for it. Rules only; no web or database code.
Each alert has a key, so one device gets it once."""
import calendar
from datetime import date, timedelta

HOURS = range(8, 21)   # alerts go out from 8 AM until 9 PM, server time


def bills_due(bills, marks, today):
    """Bills due tomorrow, and today's in case yesterday's alert couldn't go out, unless marked paid.
    marks: {month: {bill id: paid}}."""
    out = []
    for day, when in ((today, "today"), (today + timedelta(days=1), "tomorrow")):
        month, last = day.strftime("%Y-%m"), calendar.monthrange(day.year, day.month)[1]
        for b in bills:
            if min(b["due_day"], last) == day.day and not marks.get(month, {}).get(b["id"]):
                out.append({"key": f"bill:{b['id']}:{day.isoformat()}", "name": b["name"], "amount": b["amount"], "when": when})
    return out


def over(categories, month):
    """Categories that went over their limit: once per category per month."""
    return [{"key": f"over:{c['id']}:{month}", "name": c["name"], "amount": c["over"]} for c in categories if c["over"] > 0]


def dollars(cents):
    return f"{cents / 100:,.2f}"   # no currency sign: the household picks its own


def _list(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def messages(due, went_over, details):
    """[{"body", "keys"}]: one message for each kind, however many there are. Names and amounts only when
    `details` is on, since this shows on a locked phone."""
    out = []
    for when in ("today", "tomorrow"):
        bills = [b for b in due if b["when"] == when]
        if bills:
            what = _list([f"{b['name']} ({dollars(b['amount'])})" for b in bills]) if details else \
                "A bill" if len(bills) == 1 else f"{len(bills)} bills"
            out.append({"body": f"{what} {'is' if len(bills) == 1 else 'are'} due {when}.", "keys": [b["key"] for b in bills]})
    if went_over:
        what = _list([f"{c['name']} ({dollars(c['amount'])} over)" for c in went_over]) if details else \
            "A category" if len(went_over) == 1 else f"{len(went_over)} categories"
        out.append({"body": f"{what} went over the limit this month.", "keys": [c["key"] for c in went_over]})
    return out
