from pathlib import Path

import pytest

from app import db, importer

SAMPLES = Path(__file__).parent.parent / "samples"


@pytest.mark.parametrize("text,cents", [
    ("12.34", 1234), ("$1,234.56", 123456), ("-5", -500), ("(12.00)", -1200), ("12.00-", -1200),
    ("+3.5", 350), ("", None), ("  ", None),
])
def test_parse_amount(text, cents):
    assert importer.parse_amount(text) == cents


def test_parse_amount_rejects_junk():
    with pytest.raises(ValueError):
        importer.parse_amount("abc")


@pytest.mark.parametrize("text", ["11/02/2026", "2026-11-02", "11/02/26", "2026/11/02"])
def test_parse_date(text):
    assert importer.parse_date(text).isoformat() == "2026-11-02"


def test_card_csv_single_amount_column_negative_is_spend():
    rows, errors = importer.parse((SAMPLES / "sample-card.csv").read_text(), negative_is_spend=True)
    assert errors == []
    assert len(rows) == 12
    assert rows[0] == {"date": "2026-11-02", "description": "ALDI 72041", "amount": 4000}
    target_return = [r for r in rows if r["amount"] == -1000][0]
    assert target_return["description"].startswith("TARGET")
    payment = [r for r in rows if "PAYMENT" in r["description"]][0]
    assert payment["amount"] == -30000


def test_positive_is_spend_flips_sign():
    text = "Date,Description,Amount\n11/02/2026,ALDI,40.00\n11/03/2026,REFUND,-5.00\n"
    rows, _ = importer.parse(text, negative_is_spend=False)
    assert [r["amount"] for r in rows] == [4000, -500]


def test_checking_csv_with_preamble_and_debit_credit():
    rows, errors = importer.parse((SAMPLES / "sample-checking.csv").read_text())
    assert errors == []
    assert [r["amount"] for r in rows] == [-100000, 3000, 1800, 30000, 2000]


def test_bad_rows_are_reported_not_fatal():
    text = "Date,Description,Amount\nnot a date,X,1\n11/02/2026,,1\n11/02/2026,OK,-1.00\n11/02/2026,Y,abc\n"
    rows, errors = importer.parse(text)
    assert len(rows) == 1
    assert len(errors) == 3
    assert errors[0].startswith("Row 2")


def test_bad_rows_get_plain_sentences():
    """Each problem is a sentence the app writes, never Python's own error text."""
    text = ("Date,Description,Amount\nnot a date,X,1\n11/02/2026,,1\n11/02/2026,Y,abc\n11/02/2026,Z\n"
            "11/02/2026,W,\n11/02/2026,V,99999999.00\n11/02/2026,OK,-1.00\n")
    rows, errors = importer.parse(text)
    assert [r["description"] for r in rows] == ["OK"]
    assert errors == [
        "Row 2 has a date the app can't read: \u201cnot a date\u201d. Dates look like 11/02/2026 or 2026-11-02.",
        "Row 3 has no store or description.",
        "Row 4 has an amount the app can't read: \u201cabc\u201d. Amounts look like 12.34 or -12.34.",
        "Row 5 is missing columns. It has fewer cells than the header row.",
        "Row 6 has no amount.",
        "Row 7 has an amount over $10,000,000, so it was left out.",
    ]
    assert not any("index" in e or "ValueError" in e or "not an amount" in e for e in errors)


def test_missing_header():
    with pytest.raises(importer.CsvError):
        importer.parse("foo,bar\n1,2\n")


def test_bom_and_case_in_header():
    rows, _ = importer.parse("﻿Posted Date,PAYEE,Amount\n11/02/2026,Shell,-10\n")
    assert rows[0]["description"] == "Shell"


def _setup(conn):
    hh = db.create_household(conn, "Test")
    acct = conn.execute("INSERT INTO accounts (household_id, name, kind) VALUES (?, 'Card', 'credit')", (hh,)).lastrowid
    return hh, acct


def test_reimport_skips_duplicates(conn):
    hh, acct = _setup(conn)
    rows, _ = importer.parse((SAMPLES / "sample-card.csv").read_text())
    assert importer.store(conn, hh, acct, rows) == (12, 0)
    assert importer.store(conn, hh, acct, rows) == (0, 12)
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 12


def test_identical_rows_in_one_file_both_kept(conn):
    hh, acct = _setup(conn)
    rows, _ = importer.parse((SAMPLES / "sample-card.csv").read_text())
    coffees = conn.execute("SELECT COUNT(*) FROM transactions WHERE description LIKE 'STARBUCKS%'").fetchone()[0]
    assert coffees == 0
    importer.store(conn, hh, acct, rows)
    coffees = conn.execute("SELECT COUNT(*) FROM transactions WHERE description LIKE 'STARBUCKS%'").fetchone()[0]
    assert coffees == 2


def test_overlapping_download_only_adds_new_rows(conn):
    hh, acct = _setup(conn)
    first = "Date,Description,Amount\n11/01/2026,ALDI,-10\n11/02/2026,SHELL,-20\n"
    second = "Date,Description,Amount\n11/02/2026,SHELL,-20\n11/03/2026,TARGET,-30\n"
    importer.store(conn, hh, acct, importer.parse(first)[0])
    assert importer.store(conn, hh, acct, importer.parse(second)[0]) == (1, 1)


def test_same_row_on_different_accounts_is_not_a_duplicate(conn):
    hh, acct = _setup(conn)
    other = conn.execute("SELECT id FROM accounts WHERE household_id = ? AND kind = 'checking'", (hh,)).fetchone()[0]
    rows = importer.parse("Date,Description,Amount\n11/01/2026,ALDI,-10\n")[0]
    importer.store(conn, hh, acct, rows)
    assert importer.store(conn, hh, other, rows) == (1, 0)
