"""Phone alerts: the encryption, who gets what, once, and what stops them."""
import time
import urllib.error
from datetime import date, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import auth, db, demo, push, routes_budget
from app.services import alerts
from tests.conftest import PASSWORD

APPLE = "https://web.push.apple.com/device-1"
P256 = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"   # gitleaks:allow (the example printed in RFC 8291, not a real secret)
NOON = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)


@pytest.fixture
def outbox(monkeypatch):
    """What would have gone to the push services. Set outbox.result to have them answer something else."""
    class Box(list):
        result = push.SENT
    box = Box()

    def send(pem, device, message):
        box.append((device["endpoint"], message["body"]))
        return box.result
    monkeypatch.setattr(push, "send", send)
    return box


def turn_on(client, endpoint=APPLE, **more):
    return client.put("/api/me/alerts", json={"endpoint": endpoint, "p256dh": P256, "auth": AUTH, **more})


def run(when=NOON):
    conn = db.connect()
    try:
        return alerts.send_due(conn, when, auth.SESSION_IDLE, routes_budget.over_limit)
    finally:
        conn.close()


def bill_tomorrow(client, name="Rent"):
    acct = client.get("/api/state").json()["accounts"][0]["id"]
    return client.post("/api/bills", json={"name": name, "amount": 145000, "due_day": (date.today() + timedelta(days=1)).day, "account_id": acct}).json()["id"]


def overspend(client):
    s = client.get("/api/state").json()
    cat = next(c for c in s["categories"] if c["name"] == "Dining Out")
    client.put(f"/api/categories/{cat['id']}", json={**{k: cat[k] for k in ("name", "counts", "rollover")}, "monthly_limit": 1000})
    r = client.post("/api/transactions", json={"account_id": s["accounts"][0]["id"], "date": date.today().isoformat(), "description": "Dinner",
                                               "amount": 2240, "category_id": cat["id"]})
    assert r.status_code < 300, r.text


# ---------- the encryption ----------
def test_the_published_example_comes_out_exactly():
    """RFC 8291, section 5 and appendix A."""
    key = ec.derive_private_key(int.from_bytes(push._unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")), ec.SECP256R1())
    got = push.encrypt(b"When I grow up, I want to be a watermelon", P256, AUTH, key, push._unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    assert push._b64(got) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                              "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_the_request_is_signed_for_that_service_and_hides_the_words(monkeypatch):
    import jwt
    seen = {}

    class Ok:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(push, "_open", lambda req, timeout: seen.update(req=req) or Ok())
    pem = push.new_key()
    assert push.send(pem, {"endpoint": APPLE, "p256dh": P256, "auth": AUTH}, {"title": "Budget", "body": "Rent is due"}) == push.SENT
    req = seen["req"]
    token, key = req.headers["Authorization"].removeprefix("vapid t=").split(", k=")
    assert key == push.public_key(pem) and b"Rent" not in req.data and req.headers["Content-encoding"] == "aes128gcm"
    claims = jwt.decode(token, push._load(pem).public_key(), algorithms=["ES256"], audience="https://web.push.apple.com")
    assert claims["exp"] - time.time() <= 24 * 3600 and claims["sub"] == push.CONTACT


@pytest.mark.parametrize("code, result", [(410, push.GONE), (404, push.GONE), (500, push.RETRY), (429, push.RETRY)])
def test_what_the_service_answers(monkeypatch, code, result):
    def answer(req, timeout):
        raise urllib.error.HTTPError(req.full_url, code, "no", {}, None)
    monkeypatch.setattr(push, "_open", answer)
    assert push.send(push.new_key(), {"endpoint": APPLE, "p256dh": P256, "auth": AUTH}, {}) == result


@pytest.mark.parametrize("url", ["http://web.push.apple.com/x", "https://192.168.1.1/x", "https://localhost/x", "https://evil.example/fcm.googleapis.com",
                                 "https://web.push.apple.com.evil.example/x", "https://web.push.apple.com:8443/x", "https://a@web.push.apple.com/x", "https://[::1"])
def test_only_the_known_push_services(client, url):
    assert not push.allowed(url)
    assert turn_on(client, url).status_code >= 400


def test_the_real_services_are_allowed():
    assert all(push.allowed(u) for u in (APPLE, "https://fcm.googleapis.com/fcm/send/x", "https://updates.push.services.mozilla.com/wpush/v2/x",
                                         "https://wns2-by3p.notify.windows.com/w/?token=x"))


# ---------- who gets what ----------
def test_nothing_is_sent_until_someone_turns_it_on(client, outbox):
    bill_tomorrow(client)
    overspend(client)
    assert run() == 0 and outbox == []


def test_a_bill_due_tomorrow_is_sent_once(client, outbox):
    bill_tomorrow(client)
    assert turn_on(client).status_code == 200
    assert run() == 1 and run() == 0
    assert outbox == [(APPLE, "A bill is due tomorrow.")]


def test_going_over_is_sent_once_but_not_if_it_was_over_already(client, outbox):
    turn_on(client)
    overspend(client)
    run(), run()
    assert outbox == [(APPLE, "A category went over the limit this month.")]
    turn_on(client, APPLE + "b")   # another device, turned on later: that's old news there
    run()
    assert len(outbox) == 1


def test_names_and_choices(client, outbox):
    bill_tomorrow(client)
    turn_on(client, details=True)
    turn_on(client, APPLE + "b", bills=False)
    run()
    assert outbox == [(APPLE, "Rent (1,450.00) is due tomorrow.")]


def test_quiet_at_night(client, outbox):
    bill_tomorrow(client)
    turn_on(client)
    assert run(NOON.replace(hour=7)) == run(NOON.replace(hour=21)) == 0
    assert run(NOON.replace(hour=8)) == 1


def test_a_failed_send_is_tried_again_and_a_dead_device_is_forgotten(client, outbox):
    bill_tomorrow(client)
    turn_on(client)
    outbox.result = push.RETRY
    assert run() == 0
    outbox.result = push.GONE
    assert run() == 0 and len(outbox) == 2
    assert client.post("/api/me/alerts/status", json={"endpoint": APPLE}).json() == {"on": False}


@pytest.mark.parametrize("stop", ["off", "logout", "idle"])
def test_what_stops_them(client, outbox, stop):
    bill_tomorrow(client)
    turn_on(client)
    if stop == "off":
        client.post("/api/me/alerts/off", json={"endpoint": APPLE})
    elif stop == "logout":
        client.post("/api/logout", json={})
    else:
        c = db.connect()
        with c:
            c.execute("UPDATE sessions SET last_seen = 0")
        c.close()
    assert run() == 0 and outbox == []


def test_a_test_goes_only_to_your_own_device(client, outbox):
    assert client.post("/api/me/alerts/test", json={"endpoint": APPLE}).status_code == 404
    turn_on(client)
    assert client.post("/api/me/alerts/test", json={"endpoint": APPLE}).status_code == 200
    assert outbox == [(APPLE, "Alerts are working on this device.")]


def test_a_view_only_person_can_and_another_household_hears_nothing(client, outbox):
    bill_tomorrow(client)
    r = client.post("/api/admin/users", json={"username": "kid", "household": "Home", "password": PASSWORD, "role": "viewer"})
    assert r.status_code < 300, r.text
    conn = db.connect()
    with conn:
        hh = conn.execute("INSERT INTO households (name) VALUES ('Other')").lastrowid
        conn.execute("INSERT INTO settings (household_id) VALUES (?)", (hh,))
        uid = conn.execute("INSERT INTO users (username, household_id) VALUES ('other', ?)", (hh,)).lastrowid
        conn.execute("INSERT INTO push_devices (household_id, user_id, endpoint, p256dh, auth) VALUES (?,?,?,?,?)", (hh, uid, APPLE + "x", P256, AUTH))
    conn.close()
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": "kid", "password": PASSWORD}).status_code == 200
    assert turn_on(client).status_code == 200
    run()
    assert outbox == [(APPLE, "A bill is due tomorrow.")]


def test_bad_device_keys_are_refused(client):
    r = client.put("/api/me/alerts", json={"endpoint": APPLE, "p256dh": "A" * 87, "auth": AUTH})
    assert r.status_code == 422 and client.post("/api/me/alerts/status", json={"endpoint": APPLE}).json() == {"on": False}


def test_the_demo_has_no_alerts():
    assert all(demo.blocked(p) for p in ("/api/me/alerts", "/api/me/alerts/test"))


def test_the_worker_is_served_at_the_top_and_keeps_nothing(anon):
    r = anon.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"] and "'fetch'" not in r.text and "caches" not in r.text
