"""Read bank and card CSV downloads.

Banks don't agree on columns, so we look for a header row that has a date, a description,
and either one amount column or separate debit and credit columns. Amounts come out as
integer cents where positive means money spent and negative means a refund or money in.
"""
import csv
import hashlib
import io
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, datetime, timedelta

DATE_COLS = ["transaction date", "trans. date", "trans date", "date", "posted date", "post date",
             "posting date"]
DESC_COLS = ["description", "payee", "merchant", "name", "transaction description", "details", "memo"]
AMOUNT_COLS = ["amount", "transaction amount"]
DEBIT_COLS = ["debit", "debits", "debit amount", "withdrawal", "withdrawals", "withdrawal amount"]
CREDIT_COLS = ["credit", "credits", "credit amount", "deposit", "deposits", "deposit amount"]
# The bank's own id for a row, when the file has one. Read on its own, with no column picking.
REF_COLS = ["transaction id", "transaction number", "transaction #", "reference", "reference number",
            "reference no.", "reference #", "ref", "ref #", "ref no", "fitid"]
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


ROW_PROBLEMS = {
    "columns": "some columns are missing.",
    "date": "the date isn't one we can read.",
    "description": "the description is empty.",
    "amount": "the amount is empty or isn't a number.",
    "too large": "the amount is too large.",
}


def read_table(text):
    """All rows of the file as lists of cells."""
    try:
        table = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    except csv.Error:
        raise CsvError("That file isn't a CSV we can read. Download it from your bank again as CSV.")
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
    ref = _find(header, REF_COLS)
    rows, errors = [], []
    for lineno, raw in enumerate(table[start + 1:], start=start + 2):
        if not any(c.strip() for c in raw):
            continue
        problem = _row_problem(raw, d, desc, amt, deb, cred)
        if problem:   # fixed words only: nothing from the file and no exception text goes back
            errors.append(f"Line {lineno}: {ROW_PROBLEMS[problem]}")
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
        row = {"date": day.isoformat(), "description": description, "amount": cents}
        if ref is not None and ref < len(raw) and raw[ref].strip():
            row["ref"] = raw[ref].strip()[:80]
        rows.append(row)
    return rows, errors


def _row_problem(raw, d, desc, amt, deb, cred):
    """Why a row can't be imported, as a ROW_PROBLEMS key, or None."""
    need = [i for i in (d, desc, amt) if i is not None]   # debit and credit may be cut off when empty
    if any(i >= len(raw) for i in need):
        return "columns"
    try:
        parse_date(raw[d])
    except ValueError:
        return "date"
    if not clean_description(raw[desc]):
        return "description"
    cells = [raw[amt]] if amt is not None else [raw[i] for i in (deb, cred) if i is not None and i < len(raw)]
    values = []
    for cell in cells:
        try:
            values.append(parse_amount(cell))
        except ValueError:
            return "amount"
    if all(v is None for v in values):
        return "amount"
    if max(abs(v or 0) for v in values) > 10_000_000_00:
        return "too large"
    return None


def parse(text, negative_is_spend=True, columns=None):
    """Return (rows, errors). Each row is a dict with date (ISO), description, amount (cents)."""
    table = read_table(text)
    start, cols, _ = locate(table, columns)
    return read_rows(table, start, cols, negative_is_spend)


def import_keys(account_id, rows, use_ref=True):
    """A stable key per row so re-importing the same file skips what's already stored. With the
    bank's own id the key is that id; without one it's date, amount and description. Identical
    rows in one file (two $5 coffees the same day) get numbered so both are kept."""
    seen = Counter()
    keys = []
    for r in rows:
        if use_ref and r.get("ref"):
            base = ("ref", r["ref"])
            seen[base] += 1
            raw = f"{account_id}|ref|{r['ref']}|{seen[base]}"
        else:
            base = (r["date"], r["amount"], r["description"].lower())
            seen[base] += 1
            raw = f"{account_id}|{r['date']}|{r['amount']}|{r['description'].lower()}|{seen[base]}"
        keys.append(hashlib.sha256(raw.encode()).hexdigest())
    return keys


def already_have(conn, household_id, account_id, rows):
    """For each row, whether an earlier import already stored it (or it was matched to a purchase
    typed in by hand). Files imported before bank ids were read have keys without the id, so
    both kinds are checked."""
    keys, plain = import_keys(account_id, rows), import_keys(account_id, rows, use_ref=False)
    want = sorted(set(keys) | set(plain))
    have = set()
    for i in range(0, len(want), 500):
        chunk = want[i:i + 500]
        have.update(r[0] for r in conn.execute(
            f"SELECT import_key FROM transactions WHERE household_id = ? AND import_key IN ({','.join('?' * len(chunk))})",
            [household_id] + chunk))
    return [k in have or p in have for k, p in zip(keys, plain)]


# ---------- matching a bank file against purchases typed in by hand ----------
SURE_DAYS, MAYBE_DAYS = 3, 7   # banks post a day or few after the purchase
CLOSE_CENTS, CLOSE_PCT = 500, 10   # a tip, a gas hold, pending vs posted: off by up to $5 or 10%, whichever is smaller


def close_amount(bank, mine):
    """Same direction (both spent or both back) and only a little apart, but not equal."""
    if bank == mine or (bank > 0) != (mine > 0):
        return False
    return abs(bank - mine) <= min(CLOSE_CENTS, abs(bank) * CLOSE_PCT // 100)
NOISE = {"pos", "debit", "credit", "purchase", "card", "visa", "mastercard", "checkcard", "recurring", "payment",
         "the", "inc", "llc", "com", "www", "online", "store", "and", "pending", "authorized", "ach", "web"}
ALIASES = {"amzn": "amazon", "mktp": "amazon", "wal": "walmart", "wm": "walmart", "wmt": "walmart",
           "supercenter": "walmart", "sbux": "starbucks", "mcd": "mcdonalds", "mcdonald": "mcdonalds", "tgt": "target"}


def payee_words(text):
    words = re.findall(r"[a-z]+", (text or "").lower().replace("'", ""))
    return {ALIASES.get(w, w) for w in words if (len(w) >= 3 or w in ALIASES) and w not in NOISE}


def same_payee(a, b):
    """Loose store-name match: "AMZN MKTP US*2K4" and "Amazon", "STARBUCKS #123" and "Starbucks"."""
    wa, wb = payee_words(a), payee_words(b)
    if wa & wb:
        return True
    return any(x[:5] == y[:5] for x in wa for y in wb if len(x) >= 5 and len(y) >= 5)


def match(conn, household_id, account_id, rows, have):
    """For each bank row: ("imported", None) when an earlier import has it, ("logged", tx) when a
    purchase typed in by hand is the same amount, within SURE_DAYS and the same store, ("maybe", tx)
    when only the amount lines up (store differs, or up to MAYBE_DAYS apart), also ("maybe", tx) with
    tx["close"] when the store and date line up but the amount is a little off (see close_amount),
    else ("missing", None). Exact amounts are matched first. Each purchase matches one bank row at
    most, so two $5 coffees stay two. A split purchase counts as its total, and only matches exactly:
    its parts can't take a new amount from the bank."""
    out = [("imported", None) if h else ("missing", None) for h in have]
    todo = [i for i, h in enumerate(have) if not h]
    if not todo:
        return out
    days = {i: date.fromisoformat(rows[i]["date"]) for i in todo}
    lo, hi = min(days.values()) - timedelta(days=MAYBE_DAYS), max(days.values()) + timedelta(days=MAYBE_DAYS)
    logged = [dict(r) for r in conn.execute(
        "SELECT COALESCE(split_id, id) AS id, MIN(date) AS date, SUM(amount) AS amount, "
        "MAX(CASE WHEN id = COALESCE(split_id, id) THEN description END) AS description, COUNT(*) AS parts "
        "FROM transactions WHERE household_id = ? AND account_id = ? AND import_key IS NULL "
        "GROUP BY COALESCE(split_id, id) HAVING MIN(date) BETWEEN ? AND ?",
        (household_id, account_id, lo.isoformat(), hi.isoformat()))]
    by_amount = {}
    for t in logged:
        by_amount.setdefault(t["amount"], []).append(t)
    pairs = []
    for i in todo:
        for t in by_amount.get(rows[i]["amount"], []):
            gap = abs((date.fromisoformat(t["date"]) - days[i]).days)
            if gap > MAYBE_DAYS:
                continue
            named = same_payee(rows[i]["description"], t["description"] or "")
            sure = named and gap <= SURE_DAYS
            pairs.append((0 if sure else 1, 0 if named else 1, gap, i, t["id"], t))
    whole = sorted((t for t in logged if t["parts"] == 1), key=lambda t: t["amount"])
    amounts = [t["amount"] for t in whole]
    for i in todo:   # a little off: same store, within SURE_DAYS
        a = rows[i]["amount"]
        reach = min(CLOSE_CENTS, abs(a) * CLOSE_PCT // 100)
        for t in whole[bisect_left(amounts, a - reach):bisect_right(amounts, a + reach)]:
            gap = abs((date.fromisoformat(t["date"]) - days[i]).days)
            if gap <= SURE_DAYS and close_amount(a, t["amount"]) and same_payee(rows[i]["description"], t["description"] or ""):
                pairs.append((2, abs(a - t["amount"]), gap, i, t["id"], t))
    pairs.sort(key=lambda p: p[:5])
    used_rows, used_tx = set(), set()
    for rank, _, _, i, tid, t in pairs:
        if i in used_rows or tid in used_tx:
            continue
        used_rows.add(i)
        used_tx.add(tid)
        tx = {k: t[k] for k in ("id", "date", "description", "amount")}
        if rank == 2:
            tx["close"] = True
        out[i] = ("logged" if rank == 0 else "maybe", tx)
    return out


def store(conn, household_id, account_id, rows, import_id=None, pick=None):
    """Insert rows (only the indexes in pick, when given), skipping ones already imported. Keys
    come from the whole file, so picking some rows doesn't renumber the rest. Returns (added, skipped)."""
    added = 0
    for n, (r, key) in enumerate(zip(rows, import_keys(account_id, rows))):
        if pick is not None and n not in pick:
            continue
        cur = conn.execute(
            "INSERT OR IGNORE INTO transactions (household_id, account_id, date, description, amount, import_key, import_id) "
            "VALUES (?,?,?,?,?,?,?)", (household_id, account_id, r["date"], r["description"], r["amount"], key, import_id))
        added += cur.rowcount
    conn.commit()
    return added, len(rows) - added


def mark_matched(conn, household_id, account_id, rows, matches, keep=(), fix=()):
    """Give each purchase typed in by hand that a bank row matched that row's key, so the next
    import of the same file sees it as already there. That's every "logged" row, plus the close
    amounts the person tapped: keep (their amount stays) or fix (the purchase takes the bank's
    amount). Nothing else changes a purchase. Returns how many amounts were changed."""
    fixed = 0
    for n, (key, (status, tx)) in enumerate(zip(import_keys(account_id, rows), matches)):
        close = status == "maybe" and tx.get("close")
        if not (status == "logged" or (close and (n in keep or n in fix))):
            continue
        cur = conn.execute("UPDATE transactions SET import_key = ? WHERE id = ? AND household_id = ? AND import_key IS NULL "
                           "AND NOT EXISTS (SELECT 1 FROM transactions WHERE household_id = ? AND import_key = ?)",
                           (key, tx["id"], household_id, household_id, key))
        if close and n in fix and cur.rowcount:
            conn.execute("UPDATE transactions SET amount = ? WHERE id = ? AND household_id = ? AND split_id IS NULL",
                         (rows[n]["amount"], tx["id"], household_id))
            fixed += 1
    return fixed
