"""Every way to end up signed in follows the same rules: lockouts, the device limit and two-step.
And every route either needs a sign-in in its code or is on the short public list."""
from app import auth, core
from conftest import PASSWORD, confirmed_email
from test_access import PUBLIC, api_routes
from test_email import _link, outbox  # noqa: F401  (the fixture)


def test_every_route_needs_a_sign_in_unless_it_is_public():
    """Checked in the code itself, so a new route that forgets is caught before anyone calls it."""
    guards = {core.ctx, core.admin_ctx, core.server_ctx, core.loading_ctx}   # loading_ctx: signed in, view-only allowed

    def guarded(dep):
        return dep.call in guards or any(guarded(d) for d in dep.dependencies)

    open_routes = set()
    for r in api_routes():
        if not guarded(r.dependant):
            open_routes |= {(m, r.path) for m in r.methods}
    assert open_routes == PUBLIC, f"not signed-in only, and not on the public list: {open_routes - PUBLIC}"


def test_a_reset_link_doesnt_sign_you_in_or_skip_two_step(client, outbox):  # noqa: F811
    from test_two_step import _turn_on
    confirmed_email(client)
    _turn_on(client)
    client.post("/api/logout", json={})
    client.post("/api/password/forgot", json={"who": "admin"})
    reset = next(m for m in outbox if "/?reset=" in m.get_body(("plain",)).get_content())   # after the "two-step is on" alert
    r = client.post("/api/password/reset", json={"token": _link(reset), "password": "a brand new password"})
    assert r.status_code == 200 and "set-cookie" not in r.headers
    assert client.get("/api/state").status_code == 401
    again = client.post("/api/login", json={"username": "admin", "password": "a brand new password"}).json()
    assert again.get("two_step") and "ok" not in again   # still asks for the code


def test_guessing_invite_links_hits_the_device_limit(client):
    client.post("/api/logout", json={})
    for i in range(auth.IP_MAX):
        assert client.get(f"/api/invite?token=guess{i:020d}").status_code == 404
    r = client.post("/api/invite/accept", json={"token": "x" * 30, "username": "sneaky", "password": PASSWORD})
    assert r.status_code == 429


def test_guessing_the_setup_code_hits_the_device_limit(anon):
    for i in range(auth.IP_MAX):
        anon.post("/api/setup", json={"code": f"WRONG-{i}", "household": "Home", "username": "x" * 5, "password": PASSWORD})
    r = anon.post("/api/setup", json={"code": auth.SETUP_CODE, "household": "Home", "username": "admin", "password": PASSWORD})
    assert r.status_code == 429   # even the right code waits once a device has guessed this much
