"""Importing a bank file from the page: a preview first, then the import, with each account
remembering which columns its bank uses."""
import json
from pathlib import Path

from app import db

SAMPLES = Path(__file__).parent.parent / "samples"
ODD = ("Trans Dt,Payee Name,Ref,Value\n"   # nothing here matches the usual column names
       "11/02/2026,ALDI 72041,1,-40.00\n"
       "11/03/2026,SHELL OIL,2,-35.00\n"
       "11/04/2026,TARGET RETURN,3,10.00\n")
ODD_COLS = {"date": "Trans Dt", "description": "Payee Name", "amount": "Value"}


def card(client):
    return [a for a in client.get("/api/state?month=2026-11").json()["accounts"] if a["kind"] == "credit"][0]["id"]


def count(client):
    return len(client.get("/api/state?month=2026-11").json()["transactions"])


def test_preview_saves_nothing_and_shows_what_would_be_added(client):
    acct = card(client)
    r = client.post("/api/import/preview", json={"account_id": acct, "csv": (SAMPLES / "sample-card.csv").read_text()})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["needs_columns"] is False and p["how"] == "guessed"
    assert p["columns"]["date"] == "transaction date" and p["columns"]["amount"] == "amount"
    assert p["count"] == 12 and p["new"] == 12 and p["duplicates"] == 0
    assert p["rows"][0] == {"date": "2026-11-02", "description": "ALDI 72041", "amount": 4000, "have": False,
                           "n": 0, "status": "missing", "match": None}
    assert p["back_count"] == 2 and p["spent_count"] == 10
    assert p["months"] == ["2026-11"]
    assert {"name": "transaction date", "label": "Transaction Date", "example": "11/02/2026"} in p["headers"]
    assert count(client) == 0


def test_preview_marks_rows_already_imported(client):
    acct = card(client)
    first = "Date,Description,Amount\n11/01/2026,ALDI,-10\n11/02/2026,SHELL,-20\n"
    second = "Date,Description,Amount\n11/02/2026,SHELL,-20\n11/03/2026,TARGET,-30\n"
    client.post("/api/import", json={"account_id": acct, "csv": first})
    p = client.post("/api/import/preview", json={"account_id": acct, "csv": second}).json()
    assert [r["have"] for r in p["rows"]] == [True, False]
    assert p["new"] == 1 and p["duplicates"] == 1 and p["spent"] == 3000


def test_unknown_columns_ask_to_pick_then_are_remembered(client):
    acct = card(client)
    p = client.post("/api/import/preview", json={"account_id": acct, "csv": ODD}).json()
    assert p["needs_columns"] is True
    assert [h["name"] for h in p["headers"]] == ["trans dt", "payee name", "ref", "value"]
    assert p["headers"][0]["example"] == "11/02/2026"

    p = client.post("/api/import/preview", json={"account_id": acct, "csv": ODD, "columns": ODD_COLS}).json()
    assert p["how"] == "chosen" and p["new"] == 3
    assert [r["amount"] for r in p["rows"]] == [4000, 3500, -1000]
    assert count(client) == 0

    r = client.post("/api/import", json={"account_id": acct, "csv": ODD, "columns": ODD_COLS})
    assert r.status_code == 200 and r.json()["added"] == 3

    # next month's file from the same bank: no picking, even with the columns in another order
    later = "Ref,Value,Payee Name,Trans Dt\n4,-12.50,KROGER,12/01/2026\n"
    p = client.post("/api/import/preview", json={"account_id": acct, "csv": later}).json()
    assert p["needs_columns"] is False and p["how"] == "saved"
    assert p["rows"][0]["description"] == "KROGER" and p["rows"][0]["amount"] == 1250
    assert client.post("/api/import", json={"account_id": acct, "csv": later}).json()["added"] == 1


def test_sign_choice_is_kept_on_the_account(client):
    acct = card(client)
    text = "Date,Description,Amount\n11/02/2026,ALDI,40.00\n11/03/2026,REFUND,-5.00\n"
    p = client.post("/api/import/preview", json={"account_id": acct, "csv": text, "negative_is_spend": False}).json()
    assert [r["amount"] for r in p["rows"]] == [4000, -500]
    client.post("/api/import", json={"account_id": acct, "csv": text, "negative_is_spend": False})
    c = db.connect()
    row = c.execute("SELECT csv_negative_is_spend, csv_columns FROM accounts WHERE id = ?", (acct,)).fetchone()
    c.close()
    assert row[0] == 0
    assert json.loads(row[1])["description"] == "description"
    # the next preview uses it without being told
    p = client.post("/api/import/preview", json={"account_id": acct, "csv": text}).json()
    assert p["negative_is_spend"] is False and [r["amount"] for r in p["rows"]] == [4000, -500]


def test_picked_columns_that_are_not_in_the_file(client):
    acct = card(client)
    r = client.post("/api/import/preview", json={"account_id": acct, "csv": ODD, "columns": {"date": "when", "description": "who", "amount": "how much"}})
    assert r.status_code == 422
    r = client.post("/api/import/preview", json={"account_id": acct, "csv": ODD, "columns": {"date": "Trans Dt"}})
    assert r.status_code == 422 and "Pick which columns" in r.json()["detail"]


def test_a_file_with_no_header_at_all(client):
    acct = card(client)
    r = client.post("/api/import/preview", json={"account_id": acct, "csv": "11/02/2026,ALDI,-40.00\n"})
    assert r.status_code == 422


def test_debit_and_credit_columns_can_be_picked(client):
    acct = card(client)
    text = "When,Who,Out,In\n11/02/2026,ALDI,40.00,\n11/03/2026,PAYCHECK,,500.00\n"
    cols = {"date": "When", "description": "Who", "debit": "Out", "credit": "In"}
    p = client.post("/api/import/preview", json={"account_id": acct, "csv": text, "columns": cols}).json()
    assert [r["amount"] for r in p["rows"]] == [4000, -50000]
    assert p["columns"]["amount"] is None


def test_preview_only_reads_your_own_accounts(client):
    c = db.connect()
    with c:
        other = db.create_household(c, "Someone else")
        theirs = c.execute("INSERT INTO accounts (household_id, name, kind) VALUES (?, 'Their card', 'credit')", (other,)).lastrowid
    c.close()
    text = (SAMPLES / "sample-card.csv").read_text()
    assert client.post("/api/import/preview", json={"account_id": theirs, "csv": text}).status_code == 404
    assert client.post("/api/import", json={"account_id": theirs, "csv": text}).status_code == 404
