"""Someone holding a signed-in session (an unlocked phone, a shared laptop) can't take the account over:
changing the email or starting two-step needs the current password."""
from test_email import outbox, _link  # noqa: F401
from conftest import PASSWORD


def test_changing_the_email_needs_the_password(client):
    assert client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD}).status_code == 200
    for bad in ({"email": "thief@example.test"}, {"email": "thief@example.test", "password": "not my password"}):
        r = client.put("/api/me/email", json=bad)
        assert r.status_code == 403 and r.json()["detail"] == "Your password is wrong."
    assert client.get("/api/session").json()["user"]["email"] == "me@example.test"


def test_a_new_email_kills_old_reset_links(client, outbox):  # noqa: F811
    client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD})
    client.post("/api/password/forgot", json={"who": "admin"})
    token = _link(outbox[-1])
    assert client.put("/api/me/email", json={"email": "new@example.test", "password": PASSWORD}).status_code == 200
    assert client.post("/api/password/reset", json={"token": token, "password": "a brand new password"}).status_code == 400


def test_the_old_address_hears_about_a_new_email(client, outbox):  # noqa: F811
    client.put("/api/me/email", json={"email": "me@example.test", "password": PASSWORD})
    outbox.clear()
    client.put("/api/me/email", json={"email": "new@example.test", "password": PASSWORD})
    alert = [m for m in outbox if m["To"] == "me@example.test"]
    assert len(alert) == 1 and alert[0]["Subject"] == "Your budget email was changed"
    assert "new@example.test" not in alert[0].get_body(("plain",)).get_content()   # don't hand the new address to whoever reads the old inbox


def test_starting_two_step_needs_the_password(client):
    assert client.post("/api/me/two-step/start", json={}).status_code == 422
    assert client.post("/api/me/two-step/start", json={"password": "not my password"}).status_code == 403
    assert client.post("/api/me/two-step/start", json={"password": PASSWORD}).status_code == 200
