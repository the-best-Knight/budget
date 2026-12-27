"""Phone alerts: turning them on for one device, and sending what's due. Each device gets an alert once."""
import time

from .. import push
from ..domain import alerts
from ..errors import DomainError, NotFound
from ..repos import alerts as repo
from . import subscriptions as subscriptions_service

MOST_DEVICES = 10   # for one person


def public_key(conn) -> str:
    return push.public_key(repo.key(conn, push.new_key))


def status(conn, hh, user_id, endpoint) -> dict:
    d = repo.device(conn, hh, user_id, endpoint)
    return {"on": bool(d), **({k: bool(d[k]) for k in ("bills", "over", "details")} if d else {})}


def turn_on(conn, hh, user_id, session, device, already_over, month) -> None:
    """Turn alerts on for this device, or change what it gets. Categories already over when it's first turned
    on aren't news, so they count as sent."""
    if not push.allowed(device["endpoint"]) or not push.good_keys(device["p256dh"], device["auth"]):
        raise DomainError("This browser\u2019s alert service isn\u2019t supported.")
    new = repo.device(conn, hh, user_id, device["endpoint"]) is None
    if new and repo.count(conn, hh, user_id) >= MOST_DEVICES:
        raise DomainError("You have alerts on for 10 devices already. Turn one off first.")
    with conn:
        device_id = repo.add(conn, hh, user_id, session, **device)
        if new:
            repo.mark_sent(conn, device_id, [a["key"] for a in alerts.over(already_over, month)], int(time.time()))


def turn_off(conn, hh, user_id, endpoint) -> None:
    with conn:
        repo.remove(conn, hh, user_id, endpoint)


def send_test(conn, hh, user_id, endpoint, send=None) -> None:
    d = repo.device(conn, hh, user_id, endpoint)
    if d is None:
        raise NotFound("Alerts aren\u2019t on for this device.")
    result = (send or push.send)(repo.key(conn, push.new_key), d, {"title": "Budget", "body": "Alerts are working on this device."})
    if result == push.GONE:
        turn_off(conn, hh, user_id, endpoint)
        raise DomainError("This device stopped taking alerts. Turn them on again.")
    if result != push.SENT:
        raise DomainError("The alert service didn\u2019t take it. Try again in a few minutes.")


def send_due(conn, now, idle, over_limit, send=None) -> int:
    """Send every device what's new since last time. over_limit(conn, hh, month) lists a household's categories
    and how far over each is. Returns how many alerts went out."""
    if now.hour not in alerts.HOURS:
        return 0
    at, today, month, out, found = int(now.timestamp()), now.date(), now.strftime("%Y-%m"), 0, {}
    with conn:
        repo.clean(conn, at - 100 * 86400)
    for d in repo.signed_in(conn, at, idle):
        hh = d["household_id"]
        if hh not in found:
            found[hh] = (alerts.bills_due(*subscriptions_service.bills_and_marks(conn, hh, today), today), alerts.over(over_limit(conn, hh, month), month))
        already = repo.sent(conn, d["id"])
        due, went_over = ([a for a in found[hh][i] if d[k] and a["key"] not in already] for i, k in ((0, "bills"), (1, "over")))
        for m in alerts.messages(due, went_over, d["details"]):
            with conn:   # noted before it's sent, so a crash in between can't send it twice
                repo.mark_sent(conn, d["id"], m["keys"], at)
            result = (send or push.send)(repo.key(conn, push.new_key), d, {"title": "Budget", "body": m["body"]})
            with conn:
                if result == push.RETRY:
                    repo.unmark_sent(conn, d["id"], m["keys"])
                elif result == push.GONE:
                    repo.forget(conn, d["id"])
                    break
            out += result == push.SENT
    return out
