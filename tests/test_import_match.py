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


# ---------- amounts a little off: a tip, a gas hold, pending vs posted ----------
CLOSE = (HEAD +
         "11/04/2026,OLIVE GARDEN 0412,-46.00\n"   # 0 logged 42.00 the same day: $4 off, under $5 and 10%
         "11/05/2026,SHELL OIL 57442,-38.20\n"     # 1 logged 40.00 (the hold): $1.80 off
         "11/06/2026,TACO PLACE,-11.50\n"          # 2 logged 10.00: $1.50 is over 10% of 11.50, so missing
         "11/20/2026,OLIVE GARDEN 0412,-45.00\n"   # 3 same store, 16 days later: missing
         "11/07/2026,CORNER CAFE,-9.00\n")         # 4 logged 8.50 as "Bakery": another store, missing


def logged_close(client, acct):
    return {"olive": buy(client, acct, "2026-11-04", "Olive Garden", 4200),
            "shell": buy(client, acct, "2026-11-04", "Shell", 4000),
            "taco": buy(client, acct, "2026-11-06", "Taco Place", 1000),
            "bakery": buy(client, acct, "2026-11-07", "Bakery", 850)}


def amount_of(client, tx):
    return next(t["amount"] for t in month(client) if t["id"] == tx)


def test_a_little_off_is_a_maybe_with_both_amounts(client):
    acct = card(client)
    ids = logged_close(client, acct)
    p = preview(client, acct, CLOSE)
    assert [r["status"] for r in p["rows"]] == ["maybe", "maybe", "missing", "missing", "missing"]
    assert p["rows"][0]["match"] == {"id": ids["olive"], "date": "2026-11-04", "description": "Olive Garden",
                                     "amount": 4200, "close": True}
    assert p["rows"][0]["amount"] == 4600 and p["rows"][1]["match"]["amount"] == 4000


def test_close_amount_limits():
    assert importer.close_amount(4600, 4200)          # $4 off, 10% of 46 is 4.60
    assert not importer.close_amount(1150, 1000)      # $1.50 off, 10% of 11.50 is 1.15
    assert importer.close_amount(20000, 19500)        # $5 off a $200 bill
    assert not importer.close_amount(20000, 19499)    # over $5
    assert not importer.close_amount(-4600, 4200)     # a refund isn't a purchase
    assert not importer.close_amount(4200, 4200)      # equal is the exact match, not this


def test_nothing_changes_without_a_tap(client):
    acct = card(client)
    ids = logged_close(client, acct)
    before = len(month(client))
    r = client.post("/api/import", json={"account_id": acct, "csv": CLOSE}).json()
    assert (r["added"], r["updated"]) == (3, 0)   # only the missing rows
    assert amount_of(client, ids["olive"]) == 4200 and amount_of(client, ids["shell"]) == 4000
    assert len(month(client)) == before + 3
    again = preview(client, acct, CLOSE)          # untouched close rows are still asked about
    assert [r["status"] for r in again["rows"]][:2] == ["maybe", "maybe"]


def test_use_bank_amount_keep_mine_and_not_the_same(client):
    acct = card(client)
    ids = logged_close(client, acct)
    before = len(month(client))
    r = client.post("/api/import", json={"account_id": acct, "csv": CLOSE, "fix": [0], "keep": [1], "add": []}).json()
    assert (r["added"], r["updated"], r["matched"]) == (0, 1, 2)
    assert amount_of(client, ids["olive"]) == 4600   # took the bank's amount
    assert amount_of(client, ids["shell"]) == 4000   # kept
    assert len(month(client)) == before
    again = preview(client, acct, CLOSE)
    assert [r["status"] for r in again["rows"]][:2] == ["imported", "imported"]   # not asked again
    # "Not the same" is just adding the row: the logged one stays as it was
    acct2 = acct
    ids2 = buy(client, acct2, "2026-11-12", "Olive Garden", 3000)
    r = client.post("/api/import", json={"account_id": acct2, "csv": HEAD + "11/12/2026,OLIVE GARDEN,-32.00\n", "add": [0]}).json()
    assert (r["added"], r["updated"]) == (1, 0) and amount_of(client, ids2) == 3000


def test_one_tap_per_row_and_only_close_rows_can_change(client):
    acct = card(client)
    ids = logged_close(client, acct)
    before = len(month(client))
    # fix on a missing row and on an out-of-range row does nothing; add + fix on the same row only fixes
    r = client.post("/api/import", json={"account_id": acct, "csv": CLOSE, "fix": [0, 2, 99], "add": [0]}).json()
    assert (r["added"], r["updated"]) == (0, 1)
    assert amount_of(client, ids["taco"]) == 1000 and len(month(client)) == before


def test_exact_amounts_win_and_matching_stays_one_to_one(client):
    acct = card(client)
    exact = buy(client, acct, "2026-11-04", "Olive Garden", 4600)
    near = buy(client, acct, "2026-11-04", "Olive Garden", 4300)
    bank = HEAD + "11/04/2026,OLIVE GARDEN,-46.00\n11/04/2026,OLIVE GARDEN,-44.00\n11/04/2026,OLIVE GARDEN,-45.00\n"
    rows = preview(client, acct, bank)["rows"]
    assert rows[0]["status"] == "logged" and rows[0]["match"]["id"] == exact
    assert rows[1]["status"] == "maybe" and rows[1]["match"]["id"] == near   # $1 off beats $2 off
    assert rows[2]["status"] == "missing"                                    # each purchase once


def test_a_split_purchase_never_takes_a_close_amount(client):
    acct = card(client)
    tx = buy(client, acct, "2026-11-08", "Target", 6000)
    assert client.post(f"/api/transactions/{tx}/split", json={"parts": [{"amount": 4000}, {"amount": 2000}]}).status_code == 200
    assert preview(client, acct, HEAD + "11/08/2026,TARGET 0001,-62.00\n")["rows"][0]["status"] == "missing"
