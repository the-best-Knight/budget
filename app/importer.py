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


FIELDS = ("date", "description", "amount", "debit", "credit")
HEADER_ROWS = 15   # some banks put account info above the header, so look this far down


def read_table(text):
    """All rows of the file as lists of cells."""
    table = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    if len(table) > MAX_ROWS:
        raise CsvError(f"File has more than {MAX_ROWS} rows. Split it into smaller downloads.")
    return table


def _header(raw):
    return [c.strip().lower() for c in raw]


def guess_columns(table):
    """Find the header row by its usual column names. Returns (row index, {field: column name})
    or None. Names are lowercased header cells, so a saved choice still fits if the bank
    moves the columns around."""
    for start, raw in enumerate(table[:HEADER_ROWS]):
        header = _header(raw)
        found = {"date": _find(header, DATE_COLS), "description": _find(header, DESC_COLS),
                 "amount": _find(header, AMOUNT_COLS), "debit": _find(header, DEBIT_COLS),
                 "credit": _find(header, CREDIT_COLS)}
        if found["date"] is not None and found["description"] is not None and (
                found["amount"] is not None or found["debit"] is not None):
            if found["amount"] is not None:   # one amount column wins over debit and credit
                found["debit"] = found["credit"] = None
            return start, {k: (header[i] if i is not None else None) for k, i in found.items()}
    return None


def clean_columns(columns):
    """Keep only known fields with a column name. Raises CsvError if the choice can't work."""
    cols = {k: (str(columns.get(k) or "").strip().lower() or None) for k in FIELDS}
    if not cols["date"] or not cols["description"] or not (cols["amount"] or cols["debit"]):
        raise CsvError("Pick which columns hold the date, the store and the amount.")
    if cols["amount"]:
        cols["debit"] = cols["credit"] = None
    return cols


def find_columns(table, columns):
    """The first row (of the top few) that has every named column. Returns its index or None."""
    want = [v for v in columns.values() if v]
    for start, raw in enumerate(table[:HEADER_ROWS]):
        header = _header(raw)
        if all(name in header for name in want):
            return start
    return None


def locate(table, columns=None):
    """Where the header is and which columns to use: the given choice if it fits the file,
    otherwise a guess from the usual names. Returns (row index, columns, how) where how is
    "chosen" or "guessed". Raises CsvError if neither works."""
    if columns:
        cols = clean_columns(columns)
        start = find_columns(table, cols)
        if start is not None:
            return start, cols, "chosen"
    found = guess_columns(table)
    if found is None:
        if columns:
            raise CsvError("This file doesn't have the columns picked before. Pick them again.")
        raise CsvError("Couldn't find the header row. The file needs Date, Description and Amount "
                       "(or Debit and Credit) columns.")
    return found[0], found[1], "guessed"


def read_rows(table, start, columns, negative_is_spend=True):
    """Turn the rows under the header into purchases. Returns (rows, errors)."""
    header = _header(table[start])
    idx = {k: (header.index(v) if v else None) for k, v in columns.items()}
    d, desc, amt, deb, cred = (idx[k] for k in FIELDS)
    rows, errors = [], []
    for lineno, raw in enumerate(table[start + 1:], start=start + 2):
        if not any(c.strip() for c in raw):
            continue
        problem = _row_problem(raw, d, desc, amt, deb, cred)
        if problem:   # a plain sentence the app writes, never Python's own error text
            errors.append(f"Row {lineno} {problem}")
            continue
        day, description = parse_date(raw[d]), clean_description(raw[desc])
        if amt is not None:
            cents = parse_amount(raw[amt])
            if negative_is_spend:
                cents = -cents
        else:
            debit = parse_amount(raw[deb]) if deb < len(raw) else None
            credit = parse_amount(raw[cred]) if cred is not None and cred < len(raw) else None
            cents = abs(debit or 0) - abs(credit or 0)
        rows.append({"date": day.isoformat(), "description": description, "amount": cents})
    return rows, errors


def _shown(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    return "\u201c" + (t[:30] + "\u2026" if len(t) > 30 else t) + "\u201d"


def _row_problem(raw, d, desc, amt, deb, cred):
    """Why a row can't be imported, as the end of a sentence that starts "Row 12", or None."""
    need = [i for i in (d, desc, amt) if i is not None]   # debit and credit may be cut off when empty
    if any(i >= len(raw) for i in need):
        return "is missing columns. It has fewer cells than the header row."
    try:
        parse_date(raw[d])
    except ValueError:
        return f"has a date the app can't read: {_shown(raw[d])}. Dates look like 11/02/2026 or 2026-11-02."
    if not clean_description(raw[desc]):
        return "has no store or description."
    cells = [raw[amt]] if amt is not None else [raw[i] for i in (deb, cred) if i is not None and i < len(raw)]
    values = []
    for cell in cells:
        try:
            values.append(parse_amount(cell))
        except ValueError:
            return f"has an amount the app can't read: {_shown(cell)}. Amounts look like 12.34 or -12.34."
    if all(v is None for v in values):
        return "has no amount."
    if max(abs(v or 0) for v in values) > 10_000_000_00:
        return "has an amount over $10,000,000, so it was left out."
    return None


def parse(text, negative_is_spend=True, columns=None):
    """Return (rows, errors). Each row is a dict with date (ISO), description, amount (cents)."""
    table = read_table(text)
    start, cols, _ = locate(table, columns)
    return read_rows(table, start, cols, negative_is_spend)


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


def already_have(conn, household_id, account_id, rows):
    """For each row, whether an earlier import already stored it."""
    keys = import_keys(account_id, rows)
    have = set()
    for i in range(0, len(keys), 500):
        chunk = keys[i:i + 500]
        have.update(r[0] for r in conn.execute(
            f"SELECT import_key FROM transactions WHERE household_id = ? AND import_key IN ({','.join('?' * len(chunk))})",
            [household_id] + chunk))
    return [k in have for k in keys]


def store(conn, household_id, account_id, rows, import_id=None):
    """Insert rows, skipping ones already imported. Returns (added, skipped)."""
    added = 0
    for r, key in zip(rows, import_keys(account_id, rows)):
        cur = conn.execute(
            "INSERT OR IGNORE INTO transactions (household_id, account_id, date, description, amount, import_key, import_id) "
            "VALUES (?,?,?,?,?,?,?)", (household_id, account_id, r["date"], r["description"], r["amount"], key, import_id))
        added += cur.rowcount
    conn.commit()
    return added, len(rows) - added

