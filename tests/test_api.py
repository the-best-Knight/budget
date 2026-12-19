import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth, db

SAMPLES = Path(__file__).parent.parent / "samples"


def credit_account(client):
    return [a for a in client.get("/api/state?month=2026-11").json()["accounts"] if a["kind"] == "credit"][0]


def test_import_then_overview(client):
    acct = credit_account(client)
    r = client.post("/api/import", json={"account_id": acct["id"], "csv": (SAMPLES / "sample-card.csv").read_text()})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 12 and r.json()["months"] == ["2026-11"]
    again = client.post("/api/import", json={"account_id": acct["id"], "csv": (SAMPLES / "sample-card.csv").read_text()})
    assert again.json() == {**r.json(), "added": 0, "skipped": 12, "import_id": None}   # nothing new, nothing to undo

    s = client.get("/api/state?month=2026-11").json()
    assert len(s["transactions"]) == 12
    cats = {c["name"]: c["id"] for c in s["categories"]}
    gas = [t for t in s["transactions"] if t["description"].startswith("COSTCO GAS")][0]
    assert gas["auto_category_id"] == cats["Fuel"]
    # 40+35+5+5+120+30+25-10+20+15+8 = 293.00; the card payment is "Not spending"
    assert s["overview"]["spent"] == 29300
    assert s["overview"]["unsorted_count"] == 1          # parking garage
    assert client.get("/api/state?month=2026-10").json()["transactions"] == []


def test_history_is_kept_across_months(client):
    acct = credit_account(client)
    text = "Date,Description,Amount\n10/30/2026,ALDI,-10\n11/01/2026,ALDI,-20\n"
    client.post("/api/import", json={"account_id": acct["id"], "csv": text})
    assert client.get("/api/state?month=2026-10").json()["overview"]["spent"] == 1000
    assert client.get("/api/state?month=2026-11").json()["overview"]["spent"] == 2000


def test_edit_category_limit_and_rules(client):
    s = client.get("/api/state?month=2026-11").json()
    food = [c for c in s["categories"] if c["name"] == "Groceries & Food"][0]
    r = client.put(f"/api/categories/{food['id']}", json={"name": "Groceries", "monthly_limit": 50000, "counts": True})
    assert r.status_code == 200
    r = client.post("/api/rules", json={"pattern": "  Corner Market ", "category_id": food["id"]})
    assert r.status_code == 201
    s = client.get("/api/state?month=2026-11").json()
    assert s["overview"]["budget"] == 50000
    assert s["rules"][-1]["pattern"] == "corner market"


def test_bills_and_months(client):
    acct = credit_account(client)
    r = client.post("/api/bills", json={"name": "Phone", "amount": 5000, "due_day": 1, "account_id": acct["id"]})
    assert r.status_code == 201
    assert client.put("/api/months/2026-11", json={"paycheck1": 100000, "paycheck2": 100000, "checking_start": 0}).status_code == 200
    s = client.get("/api/state?month=2026-11").json()
    assert s["month_values"]["paycheck1"] == 100000
    assert client.get("/api/state?month=2026-12").json()["month_values"]["paycheck1"] is None


def test_validation(client):
    acct = credit_account(client)
    assert client.post("/api/bills", json={"name": "X", "amount": 1, "due_day": 40, "account_id": acct["id"]}).status_code == 422
    assert client.post("/api/categories", json={"name": "", "monthly_limit": 1}).status_code == 422
    assert client.get("/api/state?month=2026-13").status_code == 422
    assert client.post("/api/import", json={"account_id": acct["id"], "csv": "nope"}).status_code == 422


def test_account_in_use_cannot_be_deleted(client):
    acct = credit_account(client)
    client.post("/api/transactions", json={"date": "2026-11-02", "description": "X", "amount": 100, "account_id": acct["id"]})
    assert client.delete(f"/api/accounts/{acct['id']}", headers={"Content-Type": "application/json"}).status_code == 409


def test_households_are_isolated(client):
    conn = db.connect()
    db.add_user(conn, "friend@example.com", "Friend")
    other_acct = conn.execute("SELECT a.id FROM accounts a JOIN households h ON h.id = a.household_id "
                              "WHERE h.name = 'Friend' LIMIT 1").fetchone()[0]
    other_cat = conn.execute("SELECT c.id FROM categories c JOIN households h ON h.id = c.household_id "
                             "WHERE h.name = 'Friend' LIMIT 1").fetchone()[0]
    conn.close()
    assert other_acct not in [a["id"] for a in client.get("/api/state").json()["accounts"]]
    assert client.post("/api/import", json={"account_id": other_acct, "csv": "Date,Description,Amount\n"}).status_code == 404
    assert client.put(f"/api/categories/{other_cat}", json={"name": "Hacked", "monthly_limit": 0}).status_code == 404
    assert client.delete(f"/api/categories/{other_cat}", headers={"Content-Type": "application/json"}).status_code == 404
    mine = credit_account(client)
    r = client.post("/api/transactions", json={"date": "2026-11-02", "description": "X", "amount": 100,
                                               "account_id": mine["id"], "category_id": other_cat})
    assert r.status_code == 404


def test_writes_must_be_json_from_same_origin(client):
    assert client.post("/api/categories", content="name=x", headers={"Content-Type": "text/plain"}).status_code == 415
    r = client.post("/api/categories", json={"name": "X", "monthly_limit": 0}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_security_headers(client):
    r = client.get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert "unsafe-inline" not in r.headers["content-security-policy"]
    assert client.get("/api/state").headers["cache-control"] == "no-store"


# ---------- Cloudflare Access tokens ----------
TEAM = "https://example-team.cloudflareaccess.com"
AUD = "test-aud-tag"


@pytest.fixture
def access(client, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class FakeJWKS:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": key.public_key()})()

    monkeypatch.setattr(auth, "MODE", "cloudflare")
    monkeypatch.setattr(auth, "TEAM", TEAM)
    monkeypatch.setattr(auth, "AUD", AUD)
    monkeypatch.setattr(auth, "_jwks", FakeJWKS())
    conn = db.connect()
    db.add_user(conn, "ian@example.com", "Home")
    conn.close()

    def token(signing_key=key, **over):
        now = int(time.time())
        claims = {"email": "ian@example.com", "aud": [AUD], "iss": TEAM, "iat": now, "exp": now + 300, **over}
        return jwt.encode(claims, signing_key, algorithm="RS256")
    return token


def test_access_token_accepted(client, access):
    r = client.get("/api/state", headers={"Cf-Access-Jwt-Assertion": access(), "Host": "budget.example.org"})
    assert r.status_code == 200 and r.json()["user"] == "ian@example.com"


@pytest.mark.parametrize("bad", [
    {"aud": ["other-app"]},
    {"iss": "https://evil.cloudflareaccess.com"},
    {"exp": int(time.time()) - 10},
    {"email": None},
])
def test_access_token_rejected(client, access, bad):
    r = client.get("/api/state", headers={"Cf-Access-Jwt-Assertion": access(**bad)})
    assert r.status_code == 401


def test_access_token_wrong_key_rejected(client, access):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert client.get("/api/state", headers={"Cf-Access-Jwt-Assertion": access(signing_key=other)}).status_code == 401


def test_missing_access_token(client, access):
    assert client.get("/api/state").status_code == 401


def test_access_user_not_added_yet(client, access):
    r = client.get("/api/state", headers={"Cf-Access-Jwt-Assertion": access(email="stranger@example.com")})
    assert r.status_code == 403


def test_access_mode_ignores_session_cookie(client, access):
    # client is still holding the password-mode cookie; without a token it must not get in
    assert client.get("/api/state").status_code == 401


def test_config_checks(monkeypatch):
    monkeypatch.setattr(auth, "MODE", "cloudflare")
    monkeypatch.setattr(auth, "TEAM", "")
    with pytest.raises(RuntimeError):
        auth.check_config()
    monkeypatch.setattr(auth, "MODE", "magic")
    with pytest.raises(RuntimeError):
        auth.check_config()


def test_backup(conn, tmp_path):
    db.create_household(conn, "Test")
    path = db.backup(conn, tmp_path / "backups")
    copy = db.connect(str(path))
    assert copy.execute("SELECT name FROM households").fetchone()[0] == "Test"


def test_recent_store_names_most_used_first(client):
    from datetime import date
    acct = credit_account(client)
    today = date.today().isoformat()
    for amount, name in enumerate(["Aldi", "Shell", "Aldi"], 1):
        client.post("/api/transactions", json={"date": today, "description": name, "amount": amount * 100, "account_id": acct["id"]})
    assert client.get("/api/state").json()["stores"] == ["Aldi", "Shell"]


def test_home_screen_files(client):
    m = client.get("/static/manifest.json")
    assert m.status_code == 200 and m.json()["display"] == "standalone"
    for icon in m.json()["icons"]:
        assert client.get(icon["src"]).headers["content-type"] == "image/png"
    assert "manifest-src 'self'" in m.headers["content-security-policy"]
