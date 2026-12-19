"""Month-end import: a bank file checked against purchases typed in by hand. Every file here is made up.
Amount to the cent is the anchor, then a few days of date and a loose store name; each purchase
matches one bank row at most, nothing doubles, and nothing goes in until it's picked."""
from app import importer

HEAD = "Transaction Date,Description,Amount\n"


def card(client):
    return [a for a in client.get("/api/state?month=2026-11").json()["accounts"] if a["kind"] == "credit"][0]["id"]


def buy(client, acct, day, desc, cents):
    r = client.post("/api/transactions", json={"date": day, "description": desc, "amount": cents, "account_id": acct, "duplicate_ok": True})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def preview(client, acct, csv, **extra):
    r = client.post("/api/import/preview", json={"account_id": acct, "csv": csv, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def month(client):
    return client.get("/api/state?month=2026-11").json()["transactions"]


BANK = (HEAD +
        "11/04/2026,AMZN MKTP US*2K4,-23.45\n"      # 0 Amazon a day later: logged
        "11/06/2026,STARBUCKS #1234 SEATTLE,-5.50\n"  # 1 logged
        "11/06/2026,COFFEE HOUSE,-5.00\n"           # 2 two coffees typed in, three on the bank: two logged
        "11/06/2026,COFFEE HOUSE,-5.00\n"           # 3
        "11/07/2026,COFFEE HOUSE,-5.00\n"           # 4 one missing
        "11/16/2026,SHELL OIL 57442,-40.00\n"       # 5 same amount as "Gas" six days earlier: maybe
        "11/12/2026,NEW STORE,-12.00\n"             # 6 missing
        "11/20/2026,AMZN MKTP US*REFUND,23.45\n")   # 7 a refund isn't the purchase: missing


def logged_by_hand(client, acct):
    buy(client, acct, "2026-11-03", "Amazon", 2345)
    buy(client, acct, "2026-11-05", "Starbucks", 550)
    buy(client, acct, "2026-11-06", "Coffee", 500)
    buy(client, acct, "2026-11-06", "Coffee", 500)
    buy(client, acct, "2026-11-10", "Gas", 4000)


def test_rows_are_sorted_into_logged_maybe_and_missing(client):
    acct = card(client)
    logged_by_hand(client, acct)
    before = len(month(client))
    p = preview(client, acct, BANK)
    status = [r["status"] for r in p["rows"]]
    assert status == ["logged", "logged", "logged", "logged", "missing", "maybe", "missing", "missing"]
    assert (p["logged"], p["maybe"], p["missing"]) == (4, 1, 3)
    assert p["rows"][0]["match"]["description"] == "Amazon" and p["rows"][5]["match"]["description"] == "Gas"
    assert len(month(client)) == before   # the preview saves nothing


def test_import_adds_only_the_missing_rows_and_never_doubles(client):
    acct = card(client)
    logged_by_hand(client, acct)
    before = len(month(client))
    r = client.post("/api/import", json={"account_id": acct, "csv": BANK}).json()
    assert (r["added"], r["matched"]) == (3, 4)
    assert len(month(client)) == before + 3
    again = preview(client, acct, BANK)
    assert again["missing"] == 0 and again["maybe"] == 1 and again["logged"] == 7
    assert client.post("/api/import", json={"account_id": acct, "csv": BANK}).json()["added"] == 0
    assert len(month(client)) == before + 3


def test_a_picked_maybe_goes_in_but_a_logged_row_never_does(client):
    acct = card(client)
    logged_by_hand(client, acct)
    before = len(month(client))
    r = client.post("/api/import", json={"account_id": acct, "csv": BANK, "add": [0, 1, 5]}).json()
    assert r["added"] == 1   # only the maybe; rows 0 and 1 are already logged
    descs = [t["description"] for t in month(client)]
    assert len(descs) == before + 1 and "SHELL OIL 57442" in descs


def test_a_split_purchase_matches_its_total(client):
    acct = card(client)
    tx = buy(client, acct, "2026-11-08", "Target", 6000)
    assert client.post(f"/api/transactions/{tx}/split", json={"parts": [{"amount": 4000}, {"amount": 2000}]}).status_code == 200
    p = preview(client, acct, HEAD + "11/09/2026,TARGET 00012345,-60.00\n")
    assert p["rows"][0]["status"] == "logged" and p["rows"][0]["match"]["amount"] == 6000


def test_far_off_dates_and_other_accounts_dont_match(client):
    accts = [a for a in client.get("/api/state").json()["accounts"]]
    acct, other = card(client), next(a["id"] for a in accts if a["id"] != card(client))
    buy(client, acct, "2026-11-01", "Gas", 4000)            # 15 days off
    buy(client, other, "2026-11-15", "Gas", 4000)           # right day, wrong account
    assert preview(client, acct, HEAD + "11/16/2026,SHELL,-40.00\n")["rows"][0]["status"] == "missing"


def test_the_banks_own_id_stops_a_second_import(client):
    acct = card(client)
    first = "Date,Description,Amount,Transaction ID\n11/02/2026,ALDI 72041,-40.00,TX-0001\n"
    assert client.post("/api/import", json={"account_id": acct, "csv": first}).json()["added"] == 1
    renamed = first.replace("ALDI 72041", "ALDI STORE 72041")   # the bank cleaned up the name; same id
    assert preview(client, acct, renamed)["rows"][0]["status"] == "imported"


def test_files_imported_before_bank_ids_still_count(client, conn):
    rows = [{"date": "2026-11-02", "description": "ALDI 72041", "amount": 4000, "ref": "TX-9"}]
    old = importer.import_keys(5, rows, use_ref=False)
    new = importer.import_keys(5, rows)
    assert old != new
    hh = conn.execute("INSERT INTO households (name) VALUES ('x')").lastrowid
    acct = conn.execute("INSERT INTO accounts (household_id, name, kind) VALUES (?, 'Card', 'credit')", (hh,)).lastrowid
    rows_old = importer.import_keys(acct, rows, use_ref=False)
    conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, import_key) "
                 "VALUES (?,?,?,?,?,?)", (hh, acct, "2026-11-02", "ALDI 72041", 4000, rows_old[0]))
    assert importer.already_have(conn, hh, acct, rows) == [True]


def test_store_names_line_up_loosely():
    assert importer.same_payee("AMZN MKTP US*2K4", "Amazon")
    assert importer.same_payee("WM SUPERCENTER #1234", "Walmart")
    assert importer.same_payee("STARBUCKS #1234 SEATTLE", "starbucks coffee")
    assert not importer.same_payee("SHELL OIL 57442", "Kroger")
