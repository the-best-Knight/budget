"""Nobody gets in by guessing addresses or IDs. These tests walk every route the server has,
including ones added later, so a new route that forgets its check fails here."""
import re

import pytest
from fastapi.routing import APIRoute

from app import main
from conftest import PASSWORD

# Reachable without signing in, on purpose.
PUBLIC = {("GET", "/api/session"), ("POST", "/api/setup"), ("POST", "/api/login"), ("POST", "/api/login/code"),
          ("POST", "/api/logout"), ("POST", "/api/password/forgot"), ("POST", "/api/password/reset"),
          ("POST", "/api/passkey/start"), ("POST", "/api/passkey/login"),
          ("GET", "/api/oidc/start"), ("GET", "/api/oidc/callback"),   # sign in through your identity provider (404 unless set up)
          ("GET", "/api/invite"), ("POST", "/api/invite/accept"),   # an invite link, opened before you have an account
          ("GET", "/"), ("GET", "/static/app.js"), ("HEAD", "/static/app.js"), ("GET", "/favicon.ico"), ("GET", "/sw.js"), ("GET", "/apple-touch-icon.png"), ("GET", "/apple-touch-icon-precomposed.png")}
FILL = {"kind": "transactions", "month": "2026-11", "payday": "2026-11-20"}


def api_routes(routes=None):
    """Every route the app serves, including the ones in included routers (routes_*.py). FastAPI
    keeps those inside a wrapper, so a plain walk of app.routes sees only main.py's few."""
    for r in main.app.routes if routes is None else routes:
        if isinstance(r, APIRoute):
            yield r
        elif hasattr(r, "original_router"):
            yield from api_routes(r.original_router.routes)


def routes():
    for r in api_routes():
        for m in r.methods:
            yield m, r.path


def test_the_walk_sees_every_route():
    """Guards the walk itself: if it ever stops seeing the routers again, this fails."""
    paths = {p for _, p in routes()}
    assert len(paths) > 50 and {"/api/state", "/api/login", "/api/admin/users", "/api/{kind}/{row_id}"} <= paths


def fill(path, n=1):
    return re.sub(r"\{(\w+)\}", lambda m: FILL.get(m.group(1), str(n)), path)


def call(c, method, path, body=None):
    return c.request(method, path, json=body if body is not None else {}, headers={"Content-Type": "application/json"})


def test_the_api_map_is_hidden(anon):
    for p in ("/docs", "/redoc", "/openapi.json"):
        assert anon.get(p).status_code == 404


def test_signed_out_gets_nothing(client):
    client.post("/api/logout", json={})
    for method, path in routes():
        if (method, path) in PUBLIC:
            continue
        r = call(client, method, fill(path))
        assert r.status_code in (401, 403), f"{method} {path} answered {r.status_code} to someone signed out"


def _as(client, name):
    client.post("/api/logout", json={})
    assert client.post("/api/login", json={"username": name, "password": PASSWORD}).status_code == 200


@pytest.fixture
def two_households(client):
    """Household Home (admin) with one of everything, and an editor in a different household."""
    j = lambda m, p, b=None: call(client, m, p, b)
    st = client.get("/api/state").json()
    acct = j("POST", "/api/accounts", {"name": "Home card", "kind": "credit", "csv_negative_is_spend": True}).json()["id"]
    cat = j("POST", "/api/categories", {"name": "Home cat", "monthly_limit": 1000}).json()["id"]
    rows = {
        "accounts": (acct, {"name": "Home card", "kind": "credit", "csv_negative_is_spend": True}),
        "categories": (cat, {"name": "Home cat", "monthly_limit": 1000}),
        "rules": {"pattern": "acme", "category_id": cat},
        "bills": {"name": "Home bill", "amount": 100, "due_day": 5, "account_id": acct},
        "transactions": {"date": "2026-11-10", "description": "Home buy", "amount": 500, "account_id": acct},
        "subscriptions": {"name": "Home sub", "amount": 100, "every": "month", "start_date": "2026-11-01", "account_id": acct},
        "payments": {"account_id": acct, "date": "2026-11-20", "amount": 100},
        "incomes": {"name": "Home pay", "amount": 1000, "schedule": "monthly", "day1": 1, "hourly_rate": 1500, "shift_hours": 600},
        "income_log": {"date": "2026-11-01", "amount": 100, "source": "Home pay"},
        "goals": {"name": "Home goal", "target": 1000},
        "debts": {"name": "Home debt", "balance": 1000},
        "assets": {"name": "Home car", "value": 1000},
        "retirement": {"name": "Home tsp"},
        "trips": {"name": "Home trip"},
        "pay_parts": {"name": "Home BAH", "amount": 1000},
        "trip_pay": {"date": "2026-11-20", "amount": 100, "note": "Home advance"},
    }
    made = {}
    for kind, v in rows.items():
        if kind in ("pay_parts", "trip_pay"):   # these belong to a pay and a trip made just before
            parent = "incomes" if kind == "pay_parts" else "trips"
            v = {**v, ("income_id" if kind == "pay_parts" else "trip_id"): made[parent][0]}
        if isinstance(v, tuple):
            made[kind] = v
            continue
        r = j("POST", f"/api/{kind}", v)
        assert r.status_code == 201, (kind, r.text)
        made[kind] = (r.json()["id"], v)
    for role, house in (("editor", "Other"), ("viewer", "Home"), ("editor", "Home")):
        name = f"{role}-{house.lower()}"
        assert client.post("/api/admin/users", json={"username": name, "password": PASSWORD, "household": house, "role": role}).status_code == 201
    return made


def test_another_household_cant_touch_your_rows_by_id(client, two_households):
    made = two_households
    _as(client, "editor-other")
    for kind, (rid, body) in made.items():
        assert call(client, "PUT", f"/api/{kind}/{rid}", body).status_code == 404, kind
        assert call(client, "DELETE", f"/api/{kind}/{rid}").status_code == 404, kind
    tx, inc, log = made["transactions"][0], made["incomes"][0], made["income_log"][0]
    acct, cat, bill = made["accounts"][0], made["categories"][0], made["bills"][0]
    assert call(client, "POST", f"/api/transactions/{tx}/split", {"parts": [{"amount": 500}]}).status_code == 404
    assert call(client, "PUT", "/api/paychecks", {"income_id": inc, "payday": "2026-11-20", "shifts": [600]}).status_code == 404
    assert call(client, "DELETE", f"/api/paychecks/{inc}/2026-11-20").status_code == 404
    assert call(client, "POST", "/api/payday", {"income_id": inc, "payday": "2026-11-20", "amount": 100}).status_code == 404
    assert call(client, "POST", "/api/payday/undo", {"log_id": log, "income_id": inc, "prev_amount": 0, "prev_keep": 0}).status_code == 404
    assert call(client, "PUT", f"/api/bills/{bill}/paid", {"month": "2026-11", "paid": True}).status_code == 404
    assert call(client, "PUT", "/api/order/accounts", {"ids": [acct]}).status_code == 422
    trip, goal = made["trips"][0], made["goals"][0]
    assert call(client, "POST", f"/api/transactions/{tx}/trip", {"trip_id": None}).status_code == 404
    for path in (f"/api/trips/{trip}/settle", f"/api/trips/{trip}/open"):
        assert call(client, "POST", path).status_code == 404, path
    assert call(client, "POST", f"/api/goals/{goal}/move", {"amount": 100}).status_code == 404
    assert call(client, "PUT", f"/api/incomes/{inc}/parts", {"parts": []}).status_code == 404
    assert call(client, "POST", "/api/trip_pay", {"trip_id": trip, "date": "2026-11-20", "amount": 1}).status_code == 404
    assert call(client, "POST", "/api/pay_parts", {"income_id": inc, "name": "x"}).status_code == 404
    # pointing your own rows at theirs doesn't work either
    assert call(client, "POST", "/api/transactions", {"date": "2026-11-10", "description": "x", "amount": 1, "account_id": acct}).status_code == 404
    assert call(client, "POST", "/api/rules", {"pattern": "x", "category_id": cat}).status_code == 404
    # and nothing of theirs shows up anywhere
    seen = str(client.get("/api/state?month=2026-11").json()) + str(client.get("/api/search?q=home").json()) + client.get("/api/export").text
    assert "Home buy" not in seen and "Home bill" not in seen and "Home pay" not in seen
    # their data is untouched
    _as(client, "admin")
    st = client.get("/api/state?month=2026-11").json()
    assert any(t["description"] == "Home buy" for t in st["transactions"])


def test_admin_pages_refuse_everyone_else(client, two_households):
    for who in ("editor-home", "editor-other", "viewer-home"):
        _as(client, who)
        for method, path in routes():
            if path.startswith("/api/admin/"):
                r = call(client, method, fill(path))
                assert r.status_code == 403, f"{who}: {method} {path} answered {r.status_code}"


def test_view_only_can_look_but_not_change(client, two_households):
    _as(client, "viewer-home")
    self_service = main.SELF_SERVICE | {"/api/logout", "/api/login", "/api/login/code", "/api/setup", "/api/password/forgot",
                                        "/api/password/reset", "/api/invite/accept", "/api/passkey/start", "/api/passkey/login",
                                        "/api/me/passkeys/start", "/api/me/passkeys", "/api/me/passkeys/{pk_id}"}
    for method, path in routes():
        if method in ("GET", "HEAD") or path in self_service or path.startswith("/api/admin/") or path == OPENING_A_MONTH:
            continue
        r = call(client, method, fill(path, n=99999))
        assert r.status_code == 403, f"view-only: {method} {path} answered {r.status_code}"
    assert client.get("/api/state").status_code == 200


OPENING_A_MONTH = "/api/months/{month}/subscription-charges"   # the one write view-only people cause, as part of opening a month


def test_view_only_opening_a_month_posts_its_subscription_charges_once(client, two_households):
    st = client.get("/api/state").json()
    r = call(client, "POST", "/api/subscriptions", {"name": "Streaming", "amount": 1599, "every": "month", "start_date": "2026-01-01",
                                                    "account_id": st["accounts"][0]["id"], "category_id": st["categories"][0]["id"]})
    assert r.status_code == 201, r.text
    _as(client, "viewer-home")
    assert call(client, "POST", "/api/months/2026-10/subscription-charges").json() == {"added": 1}
    assert call(client, "POST", "/api/months/2026-10/subscription-charges").json() == {"added": 0}
    assert [t["amount"] for t in client.get("/api/state?month=2026-10").json()["transactions"] if t["description"] == "Streaming"] == [1599]
    # still view-only for everything else, the subscription itself included
    sid = r.json()["id"]
    assert call(client, "PUT", f"/api/subscriptions/{sid}", {"name": "X", "amount": 1, "every": "month", "start_date": "2026-01-01",
                                                             "account_id": st["accounts"][0]["id"]}).status_code == 403
    assert call(client, "POST", "/api/transactions", {"date": "2026-10-10", "description": "x", "amount": 1,
                                                      "account_id": st["accounts"][0]["id"]}).status_code == 403


def test_a_stranger_learns_nothing(client):
    client.post("/api/logout", json={})
    s = client.get("/api/session").json()
    assert s["user"] is None and "Home" not in str(s) and "admin" not in str(s)
    page = client.get("/")
    assert page.text == main.INDEX_HTML   # the same fixed page for everyone: no data in it
    assert page.headers["X-Robots-Tag"] == "noindex, nofollow"
    a = client.post("/api/login", json={"username": "admin", "password": "not the password"}).json()
    b = client.post("/api/login", json={"username": "nobody", "password": "not the password"}).json()
    assert a == b   # can't tell real accounts from made-up ones


def test_link_previews_use_the_saved_address_only(client, monkeypatch):
    from app import mail
    monkeypatch.setattr(mail, "app_url", lambda: "")
    assert client.get("/").text == main.INDEX_HTML and "og:image\"" not in main.INDEX_HTML
    monkeypatch.setattr(mail, "app_url", lambda: 'https://budget.example"><script>')
    page = client.get("/").text
    assert '<meta property="og:image" content="https://budget.example&quot;&gt;&lt;script&gt;/static/og.jpg">' in page
    assert "<script>" not in page.replace('<script src', '')
    assert client.get("/static/og.jpg").status_code == 200
