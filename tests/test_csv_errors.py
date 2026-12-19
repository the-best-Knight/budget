"""CSV import errors say what's wrong with a line in fixed words. Nothing from the file and no
exception text is ever sent back (CodeQL py/stack-trace-exposure)."""
from app import importer

SECRET = "ACCT-9931-SECRET"


def test_row_errors_never_echo_the_file():
    text = ("Date,Description,Amount\n"
            f"{SECRET},Coffee,1.00\n"          # bad date
            f"11/02/2026,Tea,{SECRET}\n"       # bad amount
            "11/02/2026,,1.00\n"               # empty description
            "11/02/2026\n"                     # missing columns
            "11/02/2026,Huge,999999999.00\n"   # too large
            "11/02/2026,OK,-1.00\n")
    rows, errors = importer.parse(text)
    assert len(rows) == 1
    assert errors == [
        "Line 2: the date isn't one we can read.",
        "Line 3: the amount is empty or isn't a number.",
        "Line 4: the description is empty.",
        "Line 5: some columns are missing.",
        "Line 6: the amount is too large.",
    ]
    assert not any(SECRET in e for e in errors)


def test_the_api_sends_only_fixed_messages(client):
    acct = client.get("/api/state?month=2026-11").json()["accounts"][0]["id"]
    r = client.post("/api/import", json={"account_id": acct, "csv": f"Date,Description,Amount\n{SECRET},Coffee,1.00\n"})
    assert r.status_code == 200 and SECRET not in r.text and "Traceback" not in r.text


def test_an_unreadable_file_is_a_plain_422(client):
    import csv
    acct = client.get("/api/state?month=2026-11").json()["accounts"][0]["id"]
    huge = "Date,Description,Amount\n11/02/2026,\"" + "x" * (csv.field_size_limit() + 10) + "\",1\n"
    r = client.post("/api/import", json={"account_id": acct, "csv": huge})
    assert r.status_code in (413, 422) and "x" * 50 not in r.text
