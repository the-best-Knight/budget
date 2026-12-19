"""Read bank and card CSV downloads.

Banks don't agree on columns, so we look for a header row that has a date, a description,
and either one amount column or separate debit and credit columns. Amounts come out as
integer cents where positive means money spent and negative means a refund or money in.
"""
import csv
import hashlib
import io
import re
from collections import Counter
from datetime import datetime

DATE_COLS = ["transaction date", "trans. date", "trans date", "date", "posted date", "post date",
             "posting date"]
DESC_COLS = ["description", "payee", "merchant", "name", "transaction description", "details", "memo"]
AMOUNT_COLS = ["amount", "transaction amount"]
DEBIT_COLS = ["debit", "debits", "debit amount", "withdrawal", "withdrawals", "withdrawal amount"]
CREDIT_COLS = ["credit", "credits", "credit amount", "deposit", "deposits", "deposit amount"]
DATE_FORMATS = ["%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%m-%d-%Y", "%Y/%m/%d"]

MAX_ROWS = 20000


class CsvError(ValueError):
    pass


def _find(header, names):
    for n in names:
        if n in header:
            return header.index(n)
    return None


def parse_amount(text):
    """'$1,234.56' -> 123456, '(12.00)' -> -1200, '' -> None."""
    s = (text or "").strip().replace("$", "").replace(",", "").replace(" ", "")
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    if s.endswith("-"):  # some banks write 12.00-
        neg, s = True, s[:-1]
    if not re.fullmatch(r"[+-]?\d+(\.\d{1,2})?", s):
        raise ValueError(f"not an amount: {text!r}")
    whole, _, frac = s.lstrip("+-").partition(".")
    cents = int(whole) * 100 + int((frac + "00")[:2])
    if s.startswith("-"):
        neg = not neg
    return -cents if neg else cents


def parse_date(text):
    s = (text or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"not a date: {text!r}")


def clean_description(text):
    return re.sub(r"\s+", " ", (text or "").strip())[:120]


ROW_PROBLEMS = {
    "columns": "some columns are missing.",
    "date": "the date isn't one we can read.",
    "description": "the description is empty.",
    "amount": "the amount is empty or isn't a number.",
    "too large": "the amount is too large.",
}


def parse(text, negative_is_spend=True):
    """Return (rows, errors). Each row is a dict with date (ISO), description, amount (cents)."""
    text = text.lstrip("﻿")
    try:
        reader = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        raise CsvError("That file isn't a CSV we can read. Download it from your bank again as CSV.")
    if len(reader) > MAX_ROWS:
        raise CsvError(f"File has more than {MAX_ROWS} rows. Split it into smaller downloads.")

    # Some banks put account info above the header, so check the first few rows.
    cols = None
    for start, raw in enumerate(reader[:15]):
        header = [c.strip().lower() for c in raw]
        d, desc = _find(header, DATE_COLS), _find(header, DESC_COLS)
        amt, deb, cred = _find(header, AMOUNT_COLS), _find(header, DEBIT_COLS), _find(header, CREDIT_COLS)
        if d is not None and desc is not None and (amt is not None or deb is not None):
            cols = (d, desc, amt, deb, cred)
            break
    if cols is None:
        raise CsvError("Couldn't find the header row. The file needs Date, Description and Amount "
                           "(or Debit and Credit) columns.")
    d, desc, amt, deb, cred = cols

    rows, errors = [], []
    for lineno, raw in enumerate(reader[start + 1:], start=start + 2):
        if not any(c.strip() for c in raw):
            continue
        # Each step has its own fixed message. Nothing from the file, and no exception text, is
        # ever repeated back: the messages say what's wrong, not what the cell held.
        step = "columns"
        try:
            step = "date"
            day = parse_date(raw[d])
            step = "description"
            description = clean_description(raw[desc])
            if not description:
                raise ValueError
            step = "amount"
            if amt is not None:
                cents = parse_amount(raw[amt])
                if cents is None:
                    raise ValueError
                if negative_is_spend:
                    cents = -cents
            else:
                debit = parse_amount(raw[deb]) if deb < len(raw) else None
                credit = parse_amount(raw[cred]) if cred is not None and cred < len(raw) else None
                if debit is None and credit is None:
                    raise ValueError
                cents = abs(debit or 0) - abs(credit or 0)
            if abs(cents) > 10_000_000_00:
                step = "too large"
                raise ValueError
        except IndexError:
            errors.append(f"Line {lineno}: {ROW_PROBLEMS['columns']}")
            continue
        except ValueError:
            errors.append(f"Line {lineno}: {ROW_PROBLEMS[step]}")
            continue
        rows.append({"date": day.isoformat(), "description": description, "amount": cents})
    return rows, errors


def import_keys(account_id, rows):
    """A stable key per row so re-importing the same file skips what's already stored.
    Identical rows in one file (two $5 coffees the same day) get numbered so both are kept."""
    seen = Counter()
    keys = []
    for r in rows:
        base = (r["date"], r["amount"], r["description"].lower())
        seen[base] += 1
        raw = f"{account_id}|{r['date']}|{r['amount']}|{r['description'].lower()}|{seen[base]}"
        keys.append(hashlib.sha256(raw.encode()).hexdigest())
    return keys


def store(conn, household_id, account_id, rows):
    """Insert rows, skipping ones already imported. Returns (added, skipped)."""
    added = 0
    for r, key in zip(rows, import_keys(account_id, rows)):
        cur = conn.execute(
            "INSERT OR IGNORE INTO transactions (household_id, account_id, date, description, amount, import_key) "
            "VALUES (?,?,?,?,?,?)", (household_id, account_id, r["date"], r["description"], r["amount"], key))
        added += cur.rowcount
    conn.commit()
    return added, len(rows) - added

