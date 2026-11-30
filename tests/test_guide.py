import sqlite3

import pytest

from app import db, plans

CATS = [{"id": i, "name": n, "counts": c} for i, (n, _, c, _) in enumerate(db.DEFAULT_CATEGORIES, 1)]
SPENDING = [c for c in CATS if c["counts"]]
PAY, BILLS = 500000, 180000  # $5,000 take-home, $1,800 in bills


# ---------- the math ----------
def test_every_dollar_has_a_job_leaves_nothing_over():
    plan, limits = plans.suggest("zero", PAY, BILLS, CATS)
    assert plan == 50000                                  # 10% to savings
    assert BILLS + plan + sum(limits.values()) == PAY     # nothing left unassigned
    assert set(limits) == {c["id"] for c in SPENDING}     # "Not spending" never gets a limit


def test_50_30_20():
    plan, limits = plans.suggest("503020", PAY, BILLS, CATS)
    by_name = {c["name"]: limits[c["id"]] for c in SPENDING}
    assert plan == 100000
    assert by_name["Groceries & Food"] + by_name["Fuel"] == 250000 - BILLS   # needs minus bills
    assert sum(by_name.values()) - 70000 == 150000                            # plus 30% wants
    assert all(v % 100 == 0 for v in by_name.values())                        # whole dollars


def test_50_30_20_when_bills_are_more_than_half():
    plan, limits = plans.suggest("503020", PAY, 300000, CATS)
    by_name = {c["name"]: limits[c["id"]] for c in SPENDING}
    assert by_name["Groceries & Food"] == by_name["Fuel"] == 0
    assert sum(by_name.values()) == 150000 - 50000        # the extra $500 comes out of wants


@pytest.mark.parametrize("style", plans.STYLES)
def test_nothing_goes_negative_when_bills_beat_pay(style):
    plan, limits = plans.suggest(style, 100000, 900000, CATS)
    assert plan >= 0 and all(v >= 0 for v in limits.values())


def test_scratch_is_all_zero():
    assert plans.suggest("scratch", PAY, BILLS, CATS) == (0, {c["id"]: 0 for c in SPENDING})


def test_renamed_categories_start_at_zero():
    cats = [{"id": 1, "name": "Food", "counts": 1}, {"id": 2, "name": "Other", "counts": 1}]
    plan, limits = plans.suggest("zero", PAY, BILLS, cats)
    assert limits == {1: 0, 2: PAY - BILLS - plan}


# ---------- the API ----------
def test_new_household_sees_the_guide_and_finishing_saves_it(client):
    assert client.get("/api/state").json()["settings"]["onboarded"] == 0
    r = client.post("/api/guide/suggest", json={"style": "zero", "pay": PAY, "bills": BILLS})
    assert r.status_code == 200
    s = r.json()
    limits = [{"id": c["id"], "monthly_limit": c["monthly_limit"]} for c in s["categories"]]
    r = client.post("/api/guide/done", json={"month": "2026-11", "pay": PAY, "plan": s["plan"], "limits": limits})
    assert r.status_code == 200, r.text
    st = client.get("/api/state?month=2026-11").json()
    assert st["settings"]["onboarded"] == 1 and st["settings"]["plan"] == s["plan"]
    assert st["month_values"]["paycheck1"] + st["month_values"]["paycheck2"] == PAY
    assert st["overview"]["budget"] == PAY - BILLS - s["plan"]


def test_skip(client):
    assert client.post("/api/guide/skip", json={}).status_code == 200
    assert client.get("/api/state").json()["settings"]["onboarded"] == 1


def test_cant_set_another_households_limits(client):
    client.post("/api/admin/users", json={"username": "friend", "password": "correct horse battery", "household": "Other house"})
    conn = db.connect()
    theirs = conn.execute("SELECT c.id FROM categories c JOIN households h ON h.id = c.household_id "
                          "WHERE h.name = 'Other house' LIMIT 1").fetchone()[0]
    conn.close()
    r = client.post("/api/guide/done", json={"month": "2026-11", "limits": [{"id": theirs, "monthly_limit": 1}]})
    assert r.status_code == 404
    assert client.get("/api/state").json()["settings"]["onboarded"] == 0


@pytest.mark.parametrize("body", [
    {"style": "ramsey", "pay": PAY}, {"style": "zero", "pay": -1}, {"style": "zero"},
])
def test_suggest_rejects_bad_input(client, body):
    assert client.post("/api/guide/suggest", json=body).status_code == 422


def test_guide_needs_login(anon):
    assert anon.post("/api/guide/skip", json={}).status_code == 401


# ---------- older databases ----------
def test_existing_households_skip_the_guide(tmp_path):
    path = str(tmp_path / "v2.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE households (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
        CREATE TABLE settings (household_id INTEGER PRIMARY KEY, emergency INTEGER NOT NULL DEFAULT 0,
          savings INTEGER NOT NULL DEFAULT 0, goal_emergency INTEGER NOT NULL DEFAULT 0,
          goal_savings INTEGER NOT NULL DEFAULT 0, plan INTEGER NOT NULL DEFAULT 0);
        INSERT INTO households (name) VALUES ('Home');
        INSERT INTO settings (household_id) VALUES (1);
        PRAGMA user_version = 2;
    """)
    old.close()
    conn = db.init(path)
    assert conn.execute("SELECT onboarded FROM settings").fetchone()[0] == 1
    assert db.create_household(conn, "New") and \
        conn.execute("SELECT onboarded FROM settings WHERE household_id = 2").fetchone()[0] == 0


def test_upgrade_saves_a_copy_first(tmp_path):
    path, backups = str(tmp_path / "v2.db"), tmp_path / "backups"
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE households (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);"
                      "INSERT INTO households (name) VALUES ('Home'); PRAGMA user_version = 2;")
    old.close()
    db.init(path, backup_dir=str(backups))
    [copy] = backups.glob(f"before-v{db.SCHEMA_VERSION}-*.db")
    saved = sqlite3.connect(copy)
    assert saved.execute("PRAGMA user_version").fetchone()[0] == 2      # the copy is the old version
    assert saved.execute("SELECT name FROM households").fetchone()[0] == "Home"
    saved.close()
    db.init(path, backup_dir=str(backups))                               # already current: no new copy
    assert len(list(backups.glob("before-*.db"))) == 1


def test_brand_new_database_makes_no_upgrade_copy(tmp_path):
    db.init(str(tmp_path / "new.db"), backup_dir=str(tmp_path / "backups"))
    assert not (tmp_path / "backups").exists()
