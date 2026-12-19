"""Undoing a whole import, and putting several purchases in a category at once."""
from pathlib import Path

from app import db
from conftest import PASSWORD

SAMPLES = Path(__file__).parent.parent / "samples"
J = {"Content-Type": "application/json"}   # the server only takes JSON, even for a delete
FIRST = "Date,Description,Amount\n11/01/2026,ALDI,-10\n11/02/2026,SHELL,-20\n"
SECOND = "Date,Description,Amount\n11/02/2026,SHELL,-20\n11/03/2026,TARGET,-30\n11/04/2026,KROGER,-40\n"


def card(client):
    return [a for a in client.get("/api/state?month=2026-11").json()["accounts"] if a["kind"] == "credit"][0]["id"]


def stores(client):
    return sorted(t["description"] for t in client.get("/api/state?month=2026-11").json()["transactions"])


def cats(client):
    return {c["name"]: c["id"] for c in client.get("/api/state?month=2026-11").json()["categories"]}


def test_undo_takes_out_only_that_import(client):
    acct = card(client)
    one = client.post("/api/import", json={"account_id": acct, "csv": FIRST, "file_name": "oct.csv"}).json()
    two = client.post("/api/import", json={"account_id": acct, "csv": SECOND, "file_name": "nov.csv"}).json()
    assert two["added"] == 2 and two["skipped"] == 1
    listed = client.get("/api/imports").json()["imports"]
    assert [(i["id"], i["file_name"], i["added"], i["still_here"]) for i in listed] == [
        (two["import_id"], "nov.csv", 2, 2), (one["import_id"], "oct.csv", 2, 2)]

    r = client.delete(f"/api/imports/{two['import_id']}", headers=J)
    assert r.status_code == 200 and r.json() == {"removed": 2}
    assert stores(client) == ["ALDI", "SHELL"]          # SHELL came in with the first file, so it stays
    assert [i["id"] for i in client.get("/api/imports").json()["imports"]] == [one["import_id"]]
    assert client.delete(f"/api/imports/{two['import_id']}", headers=J).status_code == 404

    # the same file again brings them back, since undo took their import keys with them
    again = client.post("/api/import", json={"account_id": acct, "csv": SECOND}).json()
    assert again["added"] == 2 and stores(client) == ["ALDI", "KROGER", "SHELL", "TARGET"]


def test_undo_also_takes_parts_split_off_later(client):
    acct = card(client)
    imp = client.post("/api/import", json={"account_id": acct, "csv": FIRST}).json()
    c = cats(client)
    aldi = [t for t in client.get("/api/state?month=2026-11").json()["transactions"] if t["description"] == "ALDI"][0]
    r = client.post(f"/api/transactions/{aldi['id']}/split", json={"parts": [
        {"amount": 600, "category_id": c["Groceries & Food"]}, {"amount": 400, "category_id": c["Shopping & Household"]}]})
    assert r.status_code == 200
    assert len(client.get("/api/state?month=2026-11").json()["transactions"]) == 3
    assert client.delete(f"/api/imports/{imp['import_id']}", headers=J).json() == {"removed": 3}
    assert client.get("/api/state?month=2026-11").json()["transactions"] == []


def test_nothing_new_means_nothing_to_undo(client):
    acct = card(client)
    client.post("/api/import", json={"account_id": acct, "csv": FIRST})
    r = client.post("/api/import", json={"account_id": acct, "csv": FIRST}).json()
    assert r["added"] == 0 and r["import_id"] is None
    assert len(client.get("/api/imports").json()["imports"]) == 1


def test_a_deleted_month_leaves_no_empty_import_in_the_list(client):
    acct = card(client)
    client.post("/api/import", json={"account_id": acct, "csv": FIRST})
    c = db.connect()
    with c:
        c.execute("DELETE FROM transactions")
    c.close()
    assert client.get("/api/imports").json()["imports"] == []


def test_start_over_clears_imports(client):
    acct = card(client)
    client.post("/api/import", json={"account_id": acct, "csv": FIRST})
    r = client.post("/api/data/start-over", json={"confirm": "Home", "password": PASSWORD})
    assert r.status_code == 200, r.text
    c = db.connect()
    n = c.execute("SELECT COUNT(*) FROM imports").fetchone()[0]
    c.close()
    assert n == 0


def test_categorize_several_and_undo(client):
    acct = card(client)
    client.post("/api/import", json={"account_id": acct, "csv": SECOND})
    tx = {t["description"]: t for t in client.get("/api/state?month=2026-11").json()["transactions"]}
    food = cats(client)["Groceries & Food"]
    picks = [tx["TARGET"]["id"], tx["KROGER"]["id"]]
    r = client.post("/api/transactions/categorize", json={"changes": [{"id": i, "category_id": food} for i in picks]})
    assert r.status_code == 200 and r.json() == {"changed": 2}
    now = {t["description"]: t["category_id"] for t in client.get("/api/state?month=2026-11").json()["transactions"]}
    assert now["TARGET"] == food and now["KROGER"] == food and now["SHELL"] is None
    # undo: each one back to what it was (automatic)
    client.post("/api/transactions/categorize", json={"changes": [{"id": i, "category_id": None} for i in picks]})
    now = {t["description"]: t["category_id"] for t in client.get("/api/state?month=2026-11").json()["transactions"]}
    assert now["TARGET"] is None and now["KROGER"] is None


def test_categorize_and_undo_stay_inside_your_household(client):
    acct = card(client)
    client.post("/api/import", json={"account_id": acct, "csv": FIRST})
    mine = client.get("/api/state?month=2026-11").json()["transactions"][0]["id"]
    c = db.connect()
    with c:
        other = db.create_household(c, "Someone else")
        their_acct = c.execute("INSERT INTO accounts (household_id, name, kind) VALUES (?, 'Card', 'credit')", (other,)).lastrowid
        their_cat = c.execute("INSERT INTO categories (household_id, name) VALUES (?, 'Theirs')", (other,)).lastrowid
        their_tx = c.execute("INSERT INTO transactions (household_id, account_id, date, description, amount) VALUES (?,?,?,?,?)",
                             (other, their_acct, "2026-11-01", "X", 100)).lastrowid
        their_imp = c.execute("INSERT INTO imports (household_id, account_id) VALUES (?, ?)", (other, their_acct)).lastrowid
    c.close()
    assert client.post("/api/transactions/categorize", json={"changes": [{"id": their_tx, "category_id": None}]}).status_code == 404
    assert client.post("/api/transactions/categorize", json={"changes": [{"id": mine, "category_id": their_cat}]}).status_code == 404
    assert client.delete(f"/api/imports/{their_imp}", headers=J).status_code == 404
    assert client.post("/api/transactions/categorize", json={"changes": []}).status_code == 422
