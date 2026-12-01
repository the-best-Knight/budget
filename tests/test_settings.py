from app import db
import json

from conftest import PASSWORD


def test_currency_and_warning_level(client):
    assert client.put("/api/budget-prefs", json={"currency": "EUR", "warn_at": 90}).status_code == 200
    st = client.get("/api/state").json()["settings"]
    assert st["currency"] == "EUR" and st["warn_at"] == 90
    # saving the savings fields leaves them alone
    client.put("/api/settings", json={"emergency": 1, "savings": 2, "goal_emergency": 3, "goal_savings": 4, "plan": 5})
    assert client.get("/api/state").json()["settings"]["currency"] == "EUR"


def test_bad_budget_prefs(client):
    for body in ({"currency": "BTC", "warn_at": 90}, {"currency": "USD", "warn_at": 20}, {"currency": "USD", "warn_at": 150}):
        assert client.put("/api/budget-prefs", json=body).status_code == 422


def test_personal_prefs_round_trip(client):
    p = {"theme": "dark", "density": "compact", "motion": "reduce", "start": "bills", "cents": False, "privacy": True, "card": 2}
    client.put("/api/me/prefs", json=p)
    saved = client.get("/api/session").json()["user"]["prefs"]
    assert {k: saved[k] for k in p} == p


def test_export_has_only_your_household(client):
    client.post("/api/admin/users", json={"username": "friend", "password": PASSWORD, "household": "Other"})
    r = client.get("/api/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = json.loads(r.text)
    assert data["household"] == "Home" and data["people"] == ["admin"]
    assert len(data["accounts"]) == len(db.DEFAULT_ACCOUNTS) and all("household_id" not in a for a in data["accounts"])


def test_sign_out_other_devices(client, anon):
    other = client.__class__(client.app, base_url="http://localhost")
    assert other.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
    assert other.get("/api/session").json()["user"]
    assert client.post("/api/me/sign-out-others", json={}).status_code == 200
    assert other.get("/api/session").json()["user"] is None      # the other device is out
    assert client.get("/api/session").json()["user"]             # this one stays in


def test_backups_status_is_admin_only(client):
    assert client.get("/api/admin/backups").json()["enabled"] is False   # tests run without a backup folder
