"""Savings buckets: money set aside for something. Kept in checking, Safe to spend leaves it alone."""
from datetime import date

from app import db
from app.domain import plan
from test_safe_to_spend import _fc

JSON = {"content-type": "application/json"}
TODAY = date.today()
MONTH = TODAY.strftime("%Y-%m")


def _state(client):
    return client.get("/api/state").json()


def _accounts(client):
    return {a["kind"]: a["id"] for a in _state(client)["accounts"]}


def _start(client, plan_amount=0):
    client.post(f"/api/checkin/{MONTH}", json={"checking": 300000, "savings": [], "cards": []})
    cat = client.post("/api/categories", json={"name": "Food", "monthly_limit": 9000000}).json()["id"]
    client.put("/api/settings", json={"plan": plan_amount})
    assert cat
    return _accounts(client)


def _bucket(client, **kw):
    r = client.post("/api/goals", json={"name": "Rental", "target": 0, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _lines(client, kind):
    return [(x["name"], x["amount"]) for x in _state(client)["safe"]["lines"] if x["kind"] == kind]


def test_buckets_come_off_the_cash():
    today = date(2026, 12, 21)
    s = plan.safe_to_spend(_fc(100000, today, bills=[]), today, 0, [], budget_left=500000,
                           buckets=[{"name": "Christmas", "amount": 30000}, {"name": "Empty", "amount": 0}])
    assert s["cash"] == 70000 and s["amount"] == 70000
    assert [x["name"] for x in s["lines"] if x["kind"] == "bucket"] == ["Christmas"]


def test_only_what_is_kept_in_checking_comes_off(client):
    a = _start(client)
    before = _state(client)["safe"]["cash"]
    _bucket(client, saved=20000, account_id=a["checking"])
    _bucket(client, name="Trip", saved=50000, account_id=a["hysa"])
    _bucket(client, name="Old goal", saved=70000)            # nobody said where it is
    assert _lines(client, "bucket") == [("Rental", -20000)]
    assert _state(client)["safe"]["cash"] == before - 20000


def test_add_and_take_out(client):
    a = _start(client)
    b = _bucket(client, account_id=a["checking"])
    move = lambda n: client.post(f"/api/goals/{b}/move", json={"amount": n}).status_code
    assert move(15000) == 200 and move(5000) == 200 and move(-8000) == 200
    assert _state(client)["goals"][0]["saved"] == 12000
    assert move(-12001) == 422 and move(0) == 422 and move(10**9) == 422
    assert _state(client)["goals"][0]["saved"] == 12000       # nothing half done
    assert _state(client)["networth"]["assets"] == _state(client)["forecast"]["now"]   # setting aside moves no money


def test_this_months_money_is_not_held_back_twice(client):
    a = _start(client, plan_amount=40000)
    b = _bucket(client, account_id=a["checking"])
    cash = _state(client)["safe"]["cash"]
    save = -sum(n for _, n in _lines(client, "save"))
    client.post(f"/api/goals/{b}/move", json={"amount": 40000})
    assert _lines(client, "save") == []                       # the whole plan went into the bucket
    assert _state(client)["safe"]["cash"] == cash + save - 40000
    client.post(f"/api/goals/{b}/move", json={"amount": -40000})
    assert _state(client)["safe"]["cash"] == cash
    # spending down what was there from before doesn't raise the plan
    g = _state(client)["goals"][0]
    client.put(f"/api/goals/{b}", json={"name": g["name"], "target": 0, "saved": 60000, "account_id": a["checking"]})
    client.post(f"/api/goals/{b}/move", json={"amount": -60000})
    assert -sum(n for _, n in _lines(client, "save")) == save


def test_where_it_can_be_kept(client):
    a = _start(client)
    r = client.post("/api/goals", json={"name": "X", "target": 0, "account_id": a["credit"]})
    assert r.status_code == 422
    assert client.post("/api/goals", json={"name": "X", "target": 0, "account_id": 9999}).status_code == 404
    b = _bucket(client, saved=100, account_id=a["hysa"])
    assert client.delete(f"/api/accounts/{a['hysa']}", headers=JSON).status_code == 200   # the account goes, the bucket stays
    assert [(g["id"], g["account_id"]) for g in _state(client)["goals"]] == [(b, None)]


def test_deleting_and_removing_a_month(client):
    a = _start(client)
    b = _bucket(client, saved=1000, account_id=a["checking"])
    client.post(f"/api/goals/{b}/move", json={"amount": 5000})
    assert client.post("/api/data/remove-month", json={"month": MONTH, "confirm": MONTH}).status_code == 200
    assert _state(client)["goals"][0]["saved"] == 1000
    client.post(f"/api/goals/{b}/move", json={"amount": 5000})
    assert client.delete(f"/api/goals/{b}", headers=JSON).status_code == 200
    assert _state(client)["goals"] == [] and _lines(client, "bucket") == []


def test_older_goals_keep_their_numbers(tmp_path):
    path = str(tmp_path / "old.db")
    db.init(path)
    c = db.connect(path)
    c.executescript("INSERT INTO households (id, name) VALUES (7, 'Old'); INSERT INTO goals (household_id, name, target, saved) VALUES (7, 'Tires', 800, 200);"
                    "DROP TABLE goal_log; ALTER TABLE goals DROP COLUMN account_id; PRAGMA user_version = 30;")
    c.close()
    db.init(path)
    c = db.connect(path)
    assert tuple(c.execute("SELECT name, target, saved, account_id FROM goals").fetchone()) == ("Tires", 800, 200, None)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert c.execute("SELECT COUNT(*) FROM goal_log").fetchone()[0] == 0
    c.close()
